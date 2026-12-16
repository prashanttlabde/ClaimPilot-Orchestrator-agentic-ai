/**
 * Run store (zustand): owns the loop that calls POST /step one node at a time.
 *
 * Why the loop lives here and not in a component: the canvas, inspector and header all react
 * to the same run, and the loop must survive re-renders. Each iteration is one HTTP request
 * (engineering rule 1), followed by one GET so the UI shows exactly what the server persisted.
 */
import { create } from "zustand";
import { api, ApiError } from "./api";
import { STOPPING, TERMINAL, type DecisionAction, type RunResponse, type StepResult } from "./types";

export type TabKey = "in" | "out" | "prompt" | "model" | "logs";
export const PACE_MS = 350;       // readable pacing between nodes (IMPLEMENTATION M4)
export const POLL_MS = 2000;      // while blocked on the officer (IMPLEMENTATION M5)

interface RunStore {
  runId: string | null;
  run: RunResponse | null;
  running: string | null;         // node whose request is in flight
  playing: boolean;
  selected: string | null;
  pinned: boolean;                // true once the user clicked a node; stops auto-follow
  tab: TabKey;
  error: string | null;
  reviewOpen: boolean;
  notice: string | null;          // toast text, e.g. "Decision recorded · audit #12"
  mode: "live" | "replay";        // "replay" is set by Replay mode (M8); never claim "live" for a recording
  load: (runId: string) => Promise<void>;
  refresh: () => Promise<RunResponse | null>;
  stepOnce: () => Promise<StepResult | null>;
  play: () => Promise<void>;
  pause: () => void;
  select: (id: string | null, pinned?: boolean) => void;
  openReview: () => void;
  closeReview: () => void;
  decide: (body: { action: DecisionAction; note?: string; payable_amount?: number | null; pin: string }) => Promise<void>;
  setNotice: (n: string | null) => void;
  setTab: (t: TabKey) => void;
  dispose: () => void;
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
let token = 0;                    // bumping it cancels a running loop
let poller: ReturnType<typeof setInterval> | null = null;

export const useRunStore = create<RunStore>((set, get) => {
  const stopPolling = () => { if (poller) { clearInterval(poller); poller = null; } };
  const startPolling = () => {
    if (poller) return;
    poller = setInterval(async () => {
      const run = await get().refresh();
      if (!run || run.status !== "awaiting_human") {
        stopPolling();
        if (run && get().playing && !TERMINAL.includes(run.status)) void get().play();   // officer decided: resume
      }
    }, POLL_MS);
  };

  return {
    runId: null, run: null, running: null, playing: false, selected: null, pinned: false, tab: "out",
    error: null, reviewOpen: false, notice: null, mode: "live",

    async load(runId) {
      token++; stopPolling();
      set({ runId, run: null, running: null, playing: false, selected: null, pinned: false, error: null, reviewOpen: false, notice: null });
      try {
        const run = await api.getRun(runId);
        set({ run });
        if (run.status === "awaiting_human") startPolling();
      } catch (e) {
        set({ error: e instanceof ApiError && e.status === 404 ? "Run not found. It may have been deleted." : String(e instanceof Error ? e.message : e) });
      }
    },

    async refresh() {
      const id = get().runId;
      if (!id) return null;
      try {
        const run = await api.getRun(id);
        if (get().runId === id) set({ run });
        return run;
      } catch (e) {
        set({ error: e instanceof Error ? e.message : String(e) });
        return null;
      }
    },

    async stepOnce() {
      const { runId, run, running } = get();
      if (!runId || !run || running || TERMINAL.includes(run.status)) return null;
      const node = run.state.plan[run.state.cursor] ?? null;
      set({ running: node, error: null });
      let result: StepResult | null = null;
      const before = run.steps.length;
      try {
        try {
          result = await api.step(runId);
        } catch (e) {
          if (e instanceof ApiError && e.status === 409) { await sleep(700); result = await api.step(runId); }   // another request was stepping
          else throw e;
        }
        const fresh = await api.getRun(runId);
        set({ run: fresh, running: null });
        if (!get().pinned && result.node) set({ selected: result.node });
        if (fresh.status === "awaiting_human") startPolling();
      } catch (e) {
        // The request may have failed on the wire (proxy/gateway timeout) after the server committed the step.
        // Check the server's truth before showing an error.
        const fresh = await api.getRun(runId).catch(() => null);
        const last = fresh?.steps[fresh.steps.length - 1];
        if (fresh && last && fresh.steps.length > before) {
          set({ run: fresh, running: null });
          if (!get().pinned) set({ selected: last.node_id });
          if (fresh.status === "awaiting_human") startPolling();
          return { run_id: runId, status: fresh.status, node: last.node_id, node_status: last.status, summary: last.summary ?? "" };
        }
        set({ running: null, error: e instanceof Error ? e.message : String(e), playing: false });
        return null;
      }
      return result;
    },

    async play() {
      const my = ++token;
      set({ playing: true });
      while (token === my) {
        const r = await get().stepOnce();
        if (!r || STOPPING.includes(r.status)) break;
        await sleep(PACE_MS);
      }
      if (token === my) {
        const status = get().run?.status;
        set({ playing: status === "awaiting_human" && !get().error });   // stay "playing" while blocked so we resume after the decision
      }
    },

    pause() { token++; set({ playing: false }); },

    select(id, pinned = true) {
      const waiting = get().run?.status === "awaiting_human";
      set({ selected: id, pinned: id === null ? false : pinned, ...(id === "human_review" && waiting ? { reviewOpen: true } : {}) });
    },
    openReview() { set({ reviewOpen: true }); },
    closeReview() { set({ reviewOpen: false }); },
    setNotice(notice) { set({ notice }); },

    /** Record the officer's decision. Errors propagate so the dialog can show the server's message next to the form. */
    async decide(body) {
      const { runId } = get();
      if (!runId) return;
      const res = await api.decide(runId, body);
      stopPolling();
      set({ reviewOpen: false, notice: `Decision recorded · audit #${res.audit_id}`, playing: true });
      await get().refresh();
      void get().play();                       // auto-resume: human_review -> comms -> audit
    },
    setTab(tab) { set({ tab }); },
    dispose() { token++; stopPolling(); },
  };
});
