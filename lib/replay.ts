/**
 * Replay mode: re-play a recorded run in the browser, one stored step at a time.
 * Why client-side: a recording already contains every step (input, output, tokens, timings), so
 * replaying needs no model call and no server state, and it can never hit a rate limit.
 * `truncateRun` is pure so the "what does the canvas look like after k steps" logic is unit-tested.
 */
import type { RunResponse, StepRow } from "./types";

const INITIAL_PLAN = ["guard", "triage", "boss_plan"];
export const MIN_DELAY_MS = 350;
export const MAX_DELAY_MS = 4000;     // original timings, capped so a 27 s vision call does not stall a live demo

/** Pause before revealing a step: its recorded latency, within [MIN, MAX]. */
export const replayDelay = (step: StepRow) => Math.min(MAX_DELAY_MS, Math.max(MIN_DELAY_MS, step.latency_ms || 0));

/** The recording as it looked after its first `k` steps (k = 0 is a run that has just been created). */
export function truncateRun(full: RunResponse, k: number): RunResponse {
  const steps = full.steps.slice(0, k);
  const last = steps[steps.length - 1];
  const planKnown = steps.some((s) => s.node_id === "boss_plan" && s.status === "done");
  const plan = planKnown ? full.state.plan : full.state.plan.filter((n) => INITIAL_PLAN.includes(n));
  let cursor = 0;
  if (last) {
    const idx = plan.indexOf(last.node_id);
    cursor = idx < 0 ? steps.length : last.status === "blocked" ? idx : idx + 1;
  }
  const status: RunResponse["status"] = k <= 0 ? "created" : k >= full.steps.length ? full.status
    : last.status === "blocked" ? "awaiting_human" : "running";
  return {
    ...full, status, steps,
    state: { ...full.state, plan, cursor },
    total_tokens: steps.reduce((a, s) => a + s.prompt_tokens + s.completion_tokens, 0),
    total_cost_usd: steps.reduce((a, s) => a + s.cost_usd, 0),
  };
}

/** What the recorded officer decided, for the banner while the replay waits at the human node. */
export function recordedDecision(full: RunResponse): { action: string; overridden: boolean } | null {
  const d = full.state.decision as { action?: string; overridden?: boolean } | null | undefined;
  return d?.action ? { action: d.action, overridden: !!d.overridden } : null;
}
