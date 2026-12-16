import type { RunResponse, RunStatus, StepRow } from "@/lib/types";

export function step(node_id: string, over: Partial<StepRow> = {}): StepRow {
  return {
    node_id, agent: node_id, model: "openai/gpt-oss-20b", prompt_version: "1.0", status: "done",
    input: { slice: { q: "in" }, messages: [{ role: "system", content: "SYSTEM PROMPT" }, { role: "user", content: "USER MSG" }] },
    output: { answer: 42 }, prompt_tokens: 300, completion_tokens: 95, latency_ms: 1200, cost_usd: 0.0001,
    fallback_used: false, error: null, summary: `${node_id} summary`,
    logs: { lines: ["a log line"], attempts: [], retries_or_skips: 0, by_model: { "openai/gpt-oss-20b": { tokens: 395, calls: 1 } } },
    headroom: { remaining_requests: 90, remaining_tokens: 7000, reset_requests_s: 1, reset_tokens_s: 1 },
    ...over,
  };
}

export function run(over: { status?: RunStatus; plan?: string[]; cursor?: number; steps?: StepRow[]; docs?: number } = {}): RunResponse {
  const plan = over.plan ?? ["guard", "triage", "boss_plan"];
  return {
    run_id: "r1", status: over.status ?? "created", intent: null, total_tokens: 0, total_cost_usd: 0.0012,
    steps: over.steps ?? [],
    state: {
      run_id: "r1", scenario: "A", channel: "upload", claim_no: "CLM-2026-0142", customer_message: "hello",
      documents: Array.from({ length: over.docs ?? 2 }, (_, i) => ({ filename: `d${i}.png`, mime: "image/png", pages: 1 })),
      plan, cursor: over.cursor ?? 0, flags: [],
    },
  };
}

export const CLAIM_PLAN = ["guard", "triage", "boss_plan", "doc_reader", "policy_rag", "claim_checker", "boss_synth", "human_review", "comms", "audit"];
export const SUPPORT_PLAN = ["guard", "triage", "boss_plan", "policy_rag", "boss_synth", "comms", "audit"];
