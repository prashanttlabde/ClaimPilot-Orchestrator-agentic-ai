/** Mirrors the FastAPI responses (api/index.py, api/graph/executor.py). */
export type RunStatus = "created" | "running" | "awaiting_human" | "completed" | "failed" | "quarantined";
export type StepStatus = "done" | "needs_human" | "quarantined" | "blocked" | "skipped" | "failed";

export interface Attempt {
  model: string;
  outcome: string;
  detail: string;
  status_code: number | null;
  headers: Record<string, string>;
}

export interface ChatMessage {
  role: string;
  content: string | Array<{ type: string; text?: string; note?: string }>;
}

export interface StepRow {
  node_id: string;
  agent: string;
  model: string | null;
  prompt_version: string | null;
  status: StepStatus;
  input: { slice?: unknown; messages?: ChatMessage[] } | null;
  output: unknown;
  prompt_tokens: number;
  completion_tokens: number;
  latency_ms: number;
  cost_usd: number;
  fallback_used: boolean;
  error: string | null;
  summary: string | null;
  logs: {
    lines: string[];
    attempts: Attempt[];
    retries_or_skips: number;
    by_model: Record<string, { tokens: number; calls: number }>;
  } | null;
  headroom: {
    remaining_requests: number | null;
    remaining_tokens: number | null;
    reset_requests_s: number | null;
    reset_tokens_s: number | null;
  } | null;
}

export interface RunState {
  run_id: string;
  scenario: string;
  channel: string;
  claim_no: string;
  customer_message: string | null;
  documents: Array<{ doc_id?: string; filename: string; mime: string; pages: number }>;
  plan: string[];
  cursor: number;
  flags: string[];
  [key: string]: unknown;
}

export interface RunResponse {
  run_id: string;
  status: RunStatus;
  intent: string | null;
  state: RunState;
  steps: StepRow[];
  total_tokens: number;
  total_cost_usd: number;
  is_recording?: boolean;
}

export interface StepResult {
  run_id: string;
  status: RunStatus;
  node: string | null;
  node_status: StepStatus | "idle";
  summary: string;
}

export const TERMINAL: RunStatus[] = ["completed", "failed", "quarantined"];
export const STOPPING: RunStatus[] = ["awaiting_human", ...TERMINAL];

export type DecisionAction = "approve" | "reject" | "request_info";

export interface Recommendation { action: DecisionAction; payable_amount: number | null; reasons: string[]; confidence: number }
export interface RuleCheck { rule: string; passed: boolean; detail: string; severity: "info" | "warn" | "block" }
export interface ClaimChecks {
  rules: RuleCheck[]; risk_score: number; red_flags: string[]; explanation: string;
  eligible_amount: number | null; remaining_sum_insured: number | null; payable_amount: number | null;
}
export interface DecisionResponse { decision: { action: DecisionAction; overridden: boolean }; audit_id: number; status: RunStatus }
export interface ReviewItem {
  run_id: string; claim_no: string; scenario: string; created_at: string; recommendation: Recommendation | null; flags: string[];
}
