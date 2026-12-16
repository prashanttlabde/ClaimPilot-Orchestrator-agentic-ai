"""Boss agent (gpt-oss-120b): plans the route, then synthesises the recommendation.

Why "plans but never acts": `plan` returns node IDs that the executor validates against an
allow-list (workflow.validate_plan); `synthesise` only recommends. The numbers a payout
depends on come from Python (rule 5) and a hard floor stops the model approving a claim
that failed a blocking rule. Only POST /decision can change a claim's status (rule 2).
"""
from __future__ import annotations

import json

from api.agents.base import (Ctx, NodeResult, PlanOut, Recommendation, ask, load_prompt,
                             messages_for_display)
from api.graph.state import RunState
from api.llm.models import GPT_OSS_120B
from api.tools.rules import DATA_RULES


def plan(state: RunState, ctx: Ctx) -> NodeResult:
    slice_ = {"triage": state.triage.model_dump(), "document_count": len(state.documents),
              "policy_no_present": bool(state.policy_no)}
    prompt = load_prompt("boss_plan")
    res, msgs = ask(ctx, agent="boss_plan", model=GPT_OSS_120B, prompt=prompt, user=json.dumps(slice_), schema=PlanOut)
    state.proposed_plan = res.parsed.plan     # the executor validates and installs it
    return NodeResult(output=res.parsed.model_dump(), prompt_version=prompt.version, router=[res],
                      input={"slice": slice_, "messages": messages_for_display(msgs)},
                      summary=f"proposed: {' → '.join(res.parsed.plan)}")


def synthesise(state: RunState, ctx: Ctx) -> NodeResult:
    if state.triage and state.triage.intent in ("support_query", "complaint"):
        return _synth_support(state)
    ext, cov, chk = state.extraction, state.coverage, state.checks
    slice_ = {
        "triage": state.triage.model_dump() if state.triage else None,
        "extraction": ext.model_dump(mode="json") if ext else None,
        "coverage": cov.model_dump() if cov else None,
        "rules": [r.model_dump() for r in chk.rules] if chk else [],
        "risk_score": chk.risk_score if chk else None, "red_flags": chk.red_flags if chk else [],
        "payable_amount_computed": chk.payable_amount if chk else None,
    }
    prompt = load_prompt("boss_synth")
    res, msgs = ask(ctx, agent="boss_synth", model=GPT_OSS_120B, prompt=prompt,
                    user=json.dumps(slice_, default=str), schema=Recommendation)
    rec: Recommendation = res.parsed
    logs = []
    blocks = [r for r in (chk.rules if chk else []) if not r.passed and r.severity == "block"]
    if blocks and rec.action == "approve":       # hard floor: the model cannot approve past a failed block rule
        rec.action = "request_info" if all(r.rule in DATA_RULES for r in blocks) else "reject"
        logs.append(f"Floor applied: model said approve but blocking rules failed -> {rec.action}")
    rec.payable_amount = chk.payable_amount if (rec.action == "approve" and chk) else None
    state.recommendation = rec
    state.requires_human = True
    amt = f" ₹{rec.payable_amount:,.0f}" if rec.payable_amount is not None else ""
    return NodeResult(output=rec.model_dump(), prompt_version=prompt.version, router=[res], logs=logs,
                      input={"slice": slice_, "messages": messages_for_display(msgs)},
                      summary=f"{rec.action.upper()}{amt} · conf {rec.confidence:.2f}")


def _synth_support(state: RunState) -> NodeResult:
    """Support flow: no LLM needed. Escalate to a human when confidence is low or it's a complaint."""
    cov = state.coverage
    low = cov is None or cov.confidence < 0.7
    state.requires_human = bool(low or state.triage.intent == "complaint")
    why = "complaint" if state.triage.intent == "complaint" else ("low confidence" if low else "confident answer")
    return NodeResult(output={"requires_human": state.requires_human, "reason": why},
                      input={"coverage": cov.model_dump() if cov else None},
                      summary=f"human review {'required' if state.requires_human else 'skipped'} ({why})")
