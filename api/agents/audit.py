"""Audit node: deterministic closing summary (no LLM).

Why: accountability needs a final record of what the AI recommended, what the human did
and what the run cost. Per-step detail is already in run_steps; this is the roll-up.
"""
from __future__ import annotations

from api.agents.base import AuditSummary, Ctx, NodeResult
from api.graph.state import RunState


def run(state: RunState, ctx: Ctx) -> NodeResult:
    a = AuditSummary(run_id=state.run_id, claim_no=state.claim_no, steps=state.steps_done + 1,
                     total_tokens=state.tokens_total, total_cost_usd=round(state.cost_total, 6),
                     ai_recommendation=state.recommendation.action if state.recommendation else None,
                     human_action=state.decision.action if state.decision else None,
                     overridden=state.decision.overridden if state.decision else None)
    state.audit = a
    return NodeResult(output=a.model_dump(), summary=f"{a.steps} steps · {a.total_tokens} tokens · ${a.total_cost_usd:.4f}")
