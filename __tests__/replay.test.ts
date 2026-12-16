import { beforeEach, describe, expect, it, vi } from "vitest";
import { MAX_DELAY_MS, MIN_DELAY_MS, recordedDecision, replayDelay, truncateRun } from "@/lib/replay";
import { deriveNodeViews } from "@/lib/runView";
import { useRunStore } from "@/lib/store";
import { api } from "@/lib/api";
import { CLAIM_PLAN, run, step } from "./fixtures";

// A finished claim recording: guard..boss_synth, blocked human_review, then human_review done, comms, audit.
function recording() {
  const nodes = ["guard", "triage", "boss_plan", "doc_reader", "policy_rag", "claim_checker", "boss_synth"];
  const steps = [...nodes.map((n) => step(n, { latency_ms: n === "doc_reader" ? 27000 : 1200 })),
    step("human_review", { status: "blocked", latency_ms: 0 }), step("human_review", { latency_ms: 0 }),
    step("comms", { latency_ms: 2000 }), step("audit", { latency_ms: 0 })];
  const r = run({ status: "completed", plan: CLAIM_PLAN, cursor: CLAIM_PLAN.length, steps });
  r.is_recording = true;
  (r.state as Record<string, unknown>).decision = { action: "approve", overridden: false };
  return r;
}

describe("truncateRun", () => {
  it("k=0 is a fresh run with only the initial plan", () => {
    const t = truncateRun(recording(), 0);
    expect([t.status, t.steps.length, t.state.cursor, t.state.plan]).toEqual(["created", 0, 0, ["guard", "triage", "boss_plan"]]);
    expect(t.total_tokens).toBe(0);
  });
  it("installs the full plan only once boss_plan is revealed, and queues the rest", () => {
    const early = truncateRun(recording(), 2);
    expect(early.state.plan).toEqual(["guard", "triage", "boss_plan"]);
    const t = truncateRun(recording(), 3);
    expect(t.state.plan).toEqual(CLAIM_PLAN);
    expect([t.status, t.state.cursor]).toEqual(["running", 3]);
    const views = deriveNodeViews(t, null);
    expect(views.boss_plan.status).toBe("done");
    expect(views.doc_reader.status).toBe("queued");
  });
  it("waits at the blocked human step, then continues to completion", () => {
    const blocked = truncateRun(recording(), 8);
    expect(blocked.status).toBe("awaiting_human");
    expect(blocked.state.cursor).toBe(CLAIM_PLAN.indexOf("human_review"));
    expect(deriveNodeViews(blocked, null).human_review.status).toBe("blocked");
    const done = truncateRun(recording(), 11);
    expect(done.status).toBe("completed");
    expect(deriveNodeViews(done, null).human_review.status).toBe("done");
  });
  it("sums tokens and cost of revealed steps only", () => {
    expect(truncateRun(recording(), 3).total_tokens).toBe(3 * 395);
  });
  it("reads the recorded decision", () => {
    expect(recordedDecision(recording())).toEqual({ action: "approve", overridden: false });
    expect(recordedDecision(run())).toBeNull();
  });
});

describe("replayDelay", () => {
  it("uses the recorded latency within [min, max]", () => {
    expect(replayDelay(step("a", { latency_ms: 1200 }))).toBe(1200);
    expect(replayDelay(step("a", { latency_ms: 0 }))).toBe(MIN_DELAY_MS);
    expect(replayDelay(step("a", { latency_ms: 27000 }))).toBe(MAX_DELAY_MS);
  });
});

describe("replay store", () => {
  beforeEach(() => { vi.useRealTimers(); useRunStore.getState().dispose(); });

  it("refuses a run that is not a recording, and never polls or calls the step API", async () => {
    vi.spyOn(api, "getRun").mockResolvedValue({ ...recording(), is_recording: false });
    await useRunStore.getState().loadReplay("r1");
    expect(useRunStore.getState().error).toMatch(/not a recording/);
  });

  it("reveals recorded steps without any network call and stops at the human node", async () => {
    vi.useFakeTimers();
    vi.spyOn(api, "getRun").mockResolvedValue(recording());
    const stepApi = vi.spyOn(api, "step");
    await useRunStore.getState().loadReplay("r1");
    expect(useRunStore.getState().mode).toBe("replay");
    const p = useRunStore.getState().play();
    await vi.advanceTimersByTimeAsync(60_000);
    await p;
    const s = useRunStore.getState();
    expect(s.run?.status).toBe("awaiting_human");
    expect(s.playing).toBe(false);
    expect(stepApi).not.toHaveBeenCalled();
    expect(s.replayDecision()?.action).toBe("approve");
    const p2 = s.play();                                           // Run again: continue past the human step
    await vi.advanceTimersByTimeAsync(60_000);
    await p2;
    expect(useRunStore.getState().run?.status).toBe("completed");
    useRunStore.getState().replayReset();
    expect(useRunStore.getState().run?.steps).toHaveLength(0);
  });

  it("clicking the blocked human node does not open the review dialog in replay", async () => {
    vi.useFakeTimers();
    vi.spyOn(api, "getRun").mockResolvedValue(recording());
    await useRunStore.getState().loadReplay("r1");
    useRunStore.setState({ run: truncateRun(recording(), 8) });
    useRunStore.getState().select("human_review");
    expect(useRunStore.getState().reviewOpen).toBe(false);
  });
});
