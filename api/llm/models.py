"""Model catalogue: free-tier limits, shadow prices and fallback chains.

Why config, not constants: Groq limits differ per account and change without
notice, so they live in one table that mirrors console.groq.com/settings/limits.
The router also learns from response headers, so a stale number here degrades
gracefully instead of breaking the demo.

Limits below were copied from this account's limits page on 2026-12-16.
Never use llama-3.1-8b-instant, llama-3.3-70b-versatile, Llama 4 or Llama Guard 4
(shut down).
"""
from __future__ import annotations

from dataclasses import dataclass

GPT_OSS_120B = "openai/gpt-oss-120b"
GPT_OSS_20B = "openai/gpt-oss-20b"
QWEN_VISION = "qwen/qwen3.8-27b"
PROMPT_GUARD = "meta-llama/llama-prompt-guard-2-86m"
SAFEGUARD = "openai/gpt-oss-safeguard-20b"


@dataclass(frozen=True)
class ModelSpec:
    rpm: int
    tpm: int
    rpd: int
    tpd: int
    in_price: float | None = None    # USD per 1M input tokens (shadow cost only; None = unknown -> 0)
    out_price: float | None = None   # USD per 1M output tokens
    vision: bool = False
    reasoning_effort: str | None = None  # default value sent to models that accept the param


MODELS: dict[str, ModelSpec] = {
    # Prices: Groq's page and third-party trackers disagree (a Dec 2026 increase is reported but
    # unconfirmed). Check groq.com/pricing before quoting a cost figure; shadow cost is indicative.
    GPT_OSS_120B: ModelSpec(10, 8_000, 100, 200_000, 0.15, 0.60, reasoning_effort="low"),
    GPT_OSS_20B: ModelSpec(10, 8_000, 100, 200_000, 0.075, 0.30, reasoning_effort="low"),
    QWEN_VISION: ModelSpec(10, 8_000, 100, 200_000, 0.80, 4.00, vision=True),
    PROMPT_GUARD: ModelSpec(10, 15_000, 100, 500_000),
    SAFEGUARD: ModelSpec(3, 2_000, 100, 200_000, reasoning_effort="low"),
}

# ARCHITECTURE §4. Vision has no substitute: the node becomes needs_human instead.
FALLBACK: dict[str, list[str]] = {
    GPT_OSS_120B: [QWEN_VISION, GPT_OSS_20B],
    GPT_OSS_20B: [QWEN_VISION, GPT_OSS_120B],
    QWEN_VISION: [],
    PROMPT_GUARD: [],
    SAFEGUARD: [],
}

# Text-only calls to the vision model (Claim Checker) have somewhere to go: only the IMAGE call
# needs a vision model, so a rate-limited text call can use a gpt-oss model instead.
TEXT_FALLBACK: dict[str, list[str]] = {QWEN_VISION: [GPT_OSS_120B, GPT_OSS_20B]}


def fallback_chain(model: str, images: int) -> list[str]:
    """Models to try after `model`, in order. With images, only vision-capable models qualify."""
    chain = FALLBACK.get(model, []) if images else TEXT_FALLBACK.get(model, FALLBACK.get(model, []))
    return [m for m in chain if MODELS[m].vision or not images]


IMAGE_TOKENS = 2_048   # ARCHITECTURE §4: each image costs about this many input tokens
MAX_IMAGES_PER_CALL = 2
MAX_WAIT_S = 8.0       # longer than this and we fall back instead of sleeping (Vercel time budget)
MAX_WAIT_LAST_RESORT_S = 30.0   # if EVERY model was skipped only for waiting, sleep on the shortest wait up to this
