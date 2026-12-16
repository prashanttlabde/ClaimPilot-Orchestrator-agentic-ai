/**
 * Pure functions that turn the API's run (plan + steps) into what the canvas draws.
 * Why pure and separate: node/edge state is the part of the UI most likely to be wrong
 * (queued vs skipped vs blocked), so it is unit-tested without React.
 */
import { EDGES, NODES, type EdgeDef } from "./graph";
import { METER_MODELS } from "./models";
import { TERMINAL, type RunResponse, type StepRow } from "./types";

export type NodeStatus =
  | "idle" | "queued" | "running" | "done" | "fallback" | "needs_human" | "blocked" | "quarantined" | "skipped" | "failed";

export interface NodeView {
  id: string;
  status: NodeStatus;
  chip: string;
  summary: string;
  meta: string;
  step: StepRow | null;
}
export type EdgeState = "idle" | "flow" | "on" | "off";

const CHIP: Record<NodeStatus, string> = {
  idle: "idle", queued: "queued", running: "running", done: "done", fallback: "↪ fallback",
  needs_human: "needs human", blocked: "waiting", quarantined: "quarantined", skipped: "skipped", failed: "failed",
};
const PASSED: NodeStatus[] = ["done", "fallback", "needs_human"];

export function lastStep(steps: StepRow[], nodeId: string): StepRow | null {
  for (let i = steps.length - 1; i >= 0; i--) if (steps[i].node_id === nodeId) return steps[i];
  return null;
}

export function formatMeta(step: StepRow | null): string {
  if (!step) return "";
  const tok = step.prompt_tokens + step.completion_tokens;
  return [tok ? `${tok.toLocaleString("en-IN")} tok` : "", step.latency_ms ? `${(step.latency_ms / 1000).toFixed(1)} s` : ""]
    .filter(Boolean).join(" · ");
}

export function deriveNodeViews(run: RunResponse | null, running: string | null): Record<string, NodeView> {
  const out: Record<string, NodeView> = {};
  const steps = run?.steps ?? [];
  const plan = run?.state.plan ?? [];
  const cursor = run?.state.cursor ?? 0;
  const planInstalled = steps.some((s) => s.node_id === "boss_plan" && s.status === "done");
  const finished = !!run && TERMINAL.includes(run.status);

  for (const n of NODES) {
    let status: NodeStatus = "idle";
    let summary = "";
    let meta = "";
    const step = n.id === "trigger" ? null : lastStep(steps, n.id);
    if (!run) {
      status = "idle";
    } else if (n.id === "trigger") {
      status = "done";
      const files = run.state.documents.length;
      summary = files ? `${files} file${files > 1 ? "s" : ""} received` : "message received";
    } else if (step) {
      status = step.status === "done" ? (step.fallback_used ? "fallback" : "done")
        : step.status === "blocked" ? (run.status === "awaiting_human" ? "blocked" : "done")
        : step.status;
      summary = step.status === "blocked" ? "Waiting for officer" : step.summary ?? "";
      meta = formatMeta(step);
    } else if (running === n.id) {
      status = "running";
    } else if (finished) {
      status = "skipped";
    } else if (plan.indexOf(n.id) >= cursor && plan.includes(n.id)) {
      status = "queued";
    } else if (planInstalled) {
      status = "skipped";
    }
    out[n.id] = { id: n.id, status, chip: CHIP[status], summary, meta, step };
  }
  return out;
}

export function deriveEdgeStates(views: Record<string, NodeView>): Record<string, EdgeState> {
  const out: Record<string, EdgeState> = {};
  const passed = (id: string) => PASSED.includes(views[id].status);
  for (const e of EDGES as EdgeDef[]) {
    const s = views[e.source], t = views[e.target];
    let state: EdgeState = "idle";
    if (s.status === "skipped" || t.status === "skipped") state = "off";
    else if (t.status === "running" && passed(e.source)) state = "flow";
    else if ((passed(e.target) || t.status === "blocked") && passed(e.source)) state = "on";
    // Alt (conditional) edges only light up when they are the route actually taken.
    if (e.alt && state === "on" && !((e.target === "policy_rag" && views.doc_reader.status === "skipped")
      || (e.target === "comms" && views.human_review.status === "skipped"))) state = "idle";
    if (e.alt && state === "off") state = "idle";
    out[e.id] = state;
  }
  return out;
}

export interface MeterRow { id: string; label: string; cap: number; tokens: number; calls: number }

/** Tokens and calls per model for this run, from each step's per-model breakdown. */
export function modelMeters(steps: StepRow[]): MeterRow[] {
  const acc: Record<string, { tokens: number; calls: number }> = {};
  for (const s of steps) {
    const by = s.logs?.by_model;
    if (by) for (const [m, v] of Object.entries(by)) {
      acc[m] = acc[m] ?? { tokens: 0, calls: 0 };
      acc[m].tokens += v.tokens; acc[m].calls += v.calls;
    }
  }
  return METER_MODELS.map((m) => ({ ...m, tokens: acc[m.id]?.tokens ?? 0, calls: acc[m.id]?.calls ?? 0 }));
}

export function statusLabel(run: RunResponse | null, running: string | null, error: string | null): { text: string; tone: "idle" | "run" | "wait" | "done" | "bad" } {
  if (error) return { text: "Error", tone: "bad" };
  if (!run) return { text: "Loading", tone: "idle" };
  if (running) return { text: `Running · ${NODES.find((n) => n.id === running)?.title ?? running}`, tone: "run" };
  switch (run.status) {
    case "awaiting_human": return { text: "Waiting for claims officer", tone: "wait" };
    case "completed": return { text: "Completed", tone: "done" };
    case "quarantined": return { text: "Quarantined", tone: "bad" };
    case "failed": return { text: "Failed", tone: "bad" };
    case "created": return { text: "Ready", tone: "idle" };
    default: return { text: "Paused", tone: "idle" };
  }
}
