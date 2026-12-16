/** Types and pure derivations for /observability (data comes from GET /api/py/observability, api/stats.py). */
export interface Meter { model: string; requests: number; tokens: number; rpd: number; tpd: number }
export interface LatencyRow { node: string; p50: number; p95: number; n: number }
export interface PerRun { run_id: string; at: string; tokens: number; cost: number; scenario: string }
export interface EvalCase { id: number; name: string; type: string; passed: boolean; tokens: number; latency_ms: number; run_id: string | null; failed: string[]; rerun_of?: { passed: boolean; failed_checks: string[] } | null }
export interface Observability {
  as_of: string; day: string;
  meters: Meter[]; latency: LatencyRow[]; per_run: PerRun[];
  daily: Array<{ day: string; runs: number; tokens: number; cost: number }>;
  avg_llm_calls_per_run: number | null; avg_tokens_per_run: number | null;
  overrides: { decisions: number; overridden: number; reasons: Array<{ note: string; count: number }> };
  fallbacks: { events: Array<{ requested: string | null; used: string; count: number }>; total: number; llm_steps: number };
  evals: { history: Array<{ eval_run_id: string; at: string; passed: number; total: number }>; cases: EvalCase[]; by_type: Record<string, { passed: number; total: number }> };
}

export const pct = (used: number, cap: number) => (cap > 0 ? Math.min(100, Math.round((used / cap) * 100)) : 0);

/** Meter state is always shown as text as well as colour (UI_UX §7: never colour alone). */
export function meterLevel(p: number): "ok" | "warn" | "high" {
  return p >= 90 ? "high" : p >= 70 ? "warn" : "ok";
}

/** UI_UX §6 rule 1: the title states the finding, not the topic. */
export function headline(o: Observability): string {
  if (o.avg_llm_calls_per_run === null) return "No runs yet: start a scenario to see the numbers";
  const busiest = o.meters.reduce((a, m) => (Math.max(pct(m.requests, m.rpd), pct(m.tokens, m.tpd)) > a.p
    ? { p: Math.max(pct(m.requests, m.rpd), pct(m.tokens, m.tpd)), m: m.model } : a), { p: 0, m: "" });
  const name = busiest.m.split("/").pop();
  return `${o.avg_llm_calls_per_run} LLM calls per run; ${busiest.p === 0 ? "no model used today" : `busiest model today (${name}) is at ${busiest.p}% of its daily cap`}`;
}

export const overrideRate = (o: Observability["overrides"]) => (o.decisions ? Math.round((o.overridden / o.decisions) * 100) : null);

export function evalSummary(o: Observability["evals"]) {
  const passed = o.cases.filter((c) => c.passed).length;
  const last = o.history[o.history.length - 1];
  return { passed, total: o.cases.length, at: last?.at ?? null };
}

export const fmtCost = (v: number) => `$${v.toFixed(4)}`;
export const seconds = (ms: number) => `${(ms / 1000).toFixed(1)}s`;
