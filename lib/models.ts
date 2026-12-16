/** Display names, TPM caps for the meters, and fallback chains (mirrors api/llm/models.py). */
export const METER_MODELS: Array<{ id: string; label: string; cap: number }> = [
  { id: "openai/gpt-oss-120b", label: "gpt-oss-120b", cap: 8000 },
  { id: "openai/gpt-oss-20b", label: "gpt-oss-20b", cap: 8000 },
  { id: "qwen/qwen3.8-27b", label: "qwen3.8-27b", cap: 8000 },
  { id: "meta-llama/llama-prompt-guard-2-86m", label: "prompt-guard-2", cap: 15000 },
];

export const FALLBACK: Record<string, string[]> = {
  "openai/gpt-oss-120b": ["qwen/qwen3.8-27b", "openai/gpt-oss-20b"],
  "openai/gpt-oss-20b": ["qwen/qwen3.8-27b", "openai/gpt-oss-120b"],
  "qwen/qwen3.8-27b": [],
  "meta-llama/llama-prompt-guard-2-86m": [],
};

export const shortModel = (id: string | null | undefined) => (id ? id.split("/").pop()! : "none");
