"""Shared agent plumbing: output schemas, prompt loading, node results and the LLM helper.

Why one module: every agent returns a Pydantic model (rule 4), loads a versioned
prompt file (rule 7), sets a per-agent token budget (rule 8) and talks to the model only
through ModelRouter (rule 3). Keeping those four things in one place means agents stay
short and the rules can't be skipped by accident.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, Protocol

from pydantic import BaseModel, Field, field_validator

from api.llm.router import RouterResult
from api.tools.rules import ClaimEvaluation, PolicyRecord, ClaimRecord, RuleCheck  # noqa: F401 (re-exported)

if TYPE_CHECKING:
    from api.llm.router import ModelRouter

# ARCHITECTURE §4 output budgets. gpt-oss reasoning tokens count against max_tokens, so the
# small ones carry headroom (see DECISIONS.md); input budgets are enforced by slicing state.
MAX_TOKENS = {"guard": 10, "triage": 400, "boss_plan": 500, "doc_reader": 1000, "policy_rag": 700,
              "claim_checker": 700, "boss_synth": 900, "comms": 600, "safeguard": 500}


# ───────────────────────── agent output schemas ─────────────────────────
class TriageResult(BaseModel):
    intent: Literal["claim_submission", "support_query", "document_only", "complaint"]
    line_of_business: Literal["health", "motor", "travel", "unknown"]
    urgency: Literal["low", "medium", "high"]
    summary: str
    confidence: float = Field(ge=0, le=1)


class LineItem(BaseModel):
    description: str
    amount: float


class ClaimExtraction(BaseModel):
    document_type: Literal["hospital_bill", "discharge_summary", "repair_estimate", "fir", "other"]
    claimant_name: str | None = None
    policy_no: str | None = None
    incident_date: date | None = None
    admission_date: date | None = None
    discharge_date: date | None = None
    diagnosis_or_damage: str | None = None
    line_items: list[LineItem] = []
    printed_total: float | None = None
    field_confidence: dict[str, float] = {}


class CoverageAnswer(BaseModel):
    answer: str
    covered: Literal["yes", "no", "partial", "unclear"]
    citations: list[str]          # clause_no values; must be in the retrieved set
    confidence: float = Field(ge=0, le=1)


def coverage_schema(allowed: set[str]) -> type[CoverageAnswer]:
    """CoverageAnswer that rejects citations outside the retrieved clause set (hallucination control)."""
    class _Checked(CoverageAnswer):
        @field_validator("citations")
        @classmethod
        def _cited_clauses_were_retrieved(cls, v: list[str]) -> list[str]:
            bad = [c for c in v if c not in allowed]
            if bad:
                raise ValueError(f"citations {bad} are not in the retrieved clauses {sorted(allowed)}")
            return v
    return _Checked


class AnomalyReport(BaseModel):
    """What the Claim Checker LLM returns; the rules themselves come from Python."""
    risk_score: float = Field(ge=0, le=1)
    red_flags: list[str]
    explanation: str


class ClaimCheckResult(BaseModel):
    rules: list[RuleCheck]
    risk_score: float
    red_flags: list[str]
    explanation: str
    eligible_amount: float | None = None          # deterministic numbers carried alongside (rule 5)
    remaining_sum_insured: float | None = None
    payable_amount: float | None = None


class Recommendation(BaseModel):
    action: Literal["approve", "reject", "request_info"]
    payable_amount: float | None = None
    reasons: list[str] = Field(max_length=4)
    confidence: float = Field(ge=0, le=1)

    @field_validator("reasons", mode="before")
    @classmethod
    def _split_glued_reasons(cls, v: object) -> object:
        """Models sometimes glue two list items into one string ('a","b'); split them back so the UI shows separate bullets."""
        if not isinstance(v, list):
            return v
        out: list[str] = []
        for r in v:
            out += [p.strip(' "') for p in re.split(r'"\s*,\s*"', r)] if isinstance(r, str) else [r]
        return out


class PlanOut(BaseModel):
    plan: list[str]
    rationale: str


class HumanDecision(BaseModel):
    action: Literal["approve", "reject", "request_info"]
    note: str | None = None
    payable_amount: float | None = None
    overridden: bool = False
    officer: str = "claims_officer"


class CommsDraft(BaseModel):
    subject: str
    body: str


class OutboundMessage(BaseModel):
    kind: Literal["settlement_letter", "rejection_letter", "document_request", "support_reply", "receipt"]
    subject: str
    body: str
    checks: list[str] = []


class OutboundVerdict(BaseModel):
    """gpt-oss-safeguard-20b verdict on a draft message (ARCHITECTURE §4, optional second layer)."""
    compliant: bool
    violations: list[str] = []


class GuardResult(BaseModel):
    verdict: Literal["safe", "unsafe", "unchecked"]
    max_score: float | None = None
    chunks_scanned: int = 0
    pii_masked: dict[str, int] = {}
    note: str = ""


class AuditSummary(BaseModel):
    run_id: str
    claim_no: str
    steps: int
    total_tokens: int
    total_cost_usd: float
    ai_recommendation: str | None
    human_action: str | None
    overridden: bool | None


# ───────────────────────── prompts ─────────────────────────
PROMPT_DIR = Path(__file__).parent / "prompts"


@dataclass(frozen=True)
class Prompt:
    name: str
    version: str
    text: str


def load_prompt(name: str) -> Prompt:
    """Prompt files start with `version: x.y`; the version is stored in run_steps (rule 7)."""
    raw = (PROMPT_DIR / f"{name}.md").read_text()
    first, _, body = raw.partition("\n")
    m = re.match(r"version:\s*(\S+)", first)
    if not m:
        raise ValueError(f"{name}.md must start with 'version: x.y'")
    return Prompt(name, m.group(1), body.strip())


# ───────────────────────── context and results ─────────────────────────
class Catalog(Protocol):
    def get_policy(self, policy_no: str) -> PolicyRecord | None: ...
    def get_claim_history(self, policy_no: str) -> list[ClaimRecord]: ...
    def search_clauses(self, query: str, product: str | None, k: int = 5) -> list[dict]: ...


class DocStore(Protocol):
    def load(self, doc_id: str) -> bytes: ...


@dataclass
class Ctx:
    router: "ModelRouter"
    catalog: Catalog
    docs: DocStore
    today: date


@dataclass
class NodeResult:
    """Everything the executor needs to persist one step and drive the state machine."""
    output: dict[str, Any]
    summary: str
    input: dict[str, Any] = field(default_factory=dict)       # masked state slice shown in the inspector
    status: Literal["done", "needs_human", "quarantined"] = "done"
    prompt_version: str | None = None
    router: list[RouterResult] = field(default_factory=list)
    logs: list[str] = field(default_factory=list)
    error: str | None = None


def messages_for_display(messages: list[dict]) -> list[dict]:
    """Inspector copy of the prompt: swap base64 images for a placeholder so rows stay small."""
    out = []
    for m in messages:
        c = m["content"]
        if isinstance(c, list):
            c = [p if p.get("type") == "text" else {"type": "image", "note": "image sent (downscaled)"} for p in c]
        out.append({"role": m["role"], "content": c})
    return out


def ask(ctx: Ctx, *, agent: str, model: str, prompt: Prompt, user: str | list,
        schema: type[BaseModel] | None, extra: list[dict] | None = None, images: int = 0,
        tools: list | None = None, reasoning_effort: str | None = None,
        max_tokens: int | None = None) -> tuple[RouterResult, list[dict]]:
    """Build [system, user, *extra], call the router with this agent's budget, return (result, messages)."""
    messages = [{"role": "system", "content": prompt.text}, {"role": "user", "content": user}, *(extra or [])]
    res = ctx.router.call(agent=agent, model=model, messages=messages, schema=schema, images=images,
                          tools=tools, max_tokens=max_tokens or MAX_TOKENS[agent], reasoning_effort=reasoning_effort)
    return res, messages
