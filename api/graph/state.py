"""RunState: the single JSON document that flows through the graph (stored in runs.state).

Why one state object: each node reads only the slice it needs and writes one field,
so the whole run is resumable from the database after any request, and the inspector
can show exactly what each agent saw. `pii_map` (token -> real value) never leaves the server.
"""
from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel

from api.agents.base import (AuditSummary, ClaimCheckResult, ClaimExtraction, CoverageAnswer, GuardResult,
                             HumanDecision, OutboundMessage, Recommendation, TriageResult)


class DocRef(BaseModel):
    doc_id: str
    filename: str
    mime: str
    pages: int = 1
    has_text: bool = False
    text: str | None = None         # text layer (PII-masked by the guard node) for born-digital PDFs


class RunState(BaseModel):
    run_id: str
    scenario: str
    channel: Literal["upload", "chat", "email"] = "upload"
    claim_no: str = ""
    created_on: date
    customer_message: str | None = None
    masked_message: str | None = None
    policy_no: str | None = None
    documents: list[DocRef] = []
    masked_text: str | None = None
    pii_map: dict[str, str] = {}
    guard: GuardResult | None = None
    plan: list[str] = []
    proposed_plan: list[str] | None = None
    cursor: int = 0
    triage: TriageResult | None = None
    extraction: ClaimExtraction | None = None
    coverage: CoverageAnswer | None = None
    checks: ClaimCheckResult | None = None
    recommendation: Recommendation | None = None
    requires_human: bool | None = None       # None = not decided yet; claims always True
    decision: HumanDecision | None = None
    comms: OutboundMessage | None = None
    audit: AuditSummary | None = None
    flags: list[str] = []                    # reasons a node escalated to a human
    tokens_total: int = 0
    cost_total: float = 0.0
    steps_done: int = 0
