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
  documents: Array<{ filename: string; mime: string; pages: number }>;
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
