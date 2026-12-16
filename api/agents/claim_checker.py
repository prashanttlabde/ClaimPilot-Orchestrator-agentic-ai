"""Claim Checker node: deterministic rules first, then an LLM look for anomalies (qwen3.8-27b).

Why: eligibility is arithmetic and dates, so `rules.evaluate_claim` (Python, unit-tested)
decides pass/fail. The model receives those results and must not repeat them; it only flags
what rules can't see (diagnosis vs billed items, odd prices, history patterns). Policy and
history come from read-only SQL tools called by this code.
"""
from __future__ import annotations

import json

from api.agents.base import AnomalyReport, ClaimCheckResult, Ctx, NodeResult, ask, load_prompt, messages_for_display
from api.graph.state import RunState
from api.llm.models import QWEN_VISION
from api.tools.rules import ClaimFields, evaluate_claim


def run(state: RunState, ctx: Ctx) -> NodeResult:
    ext = state.extraction
    policy_no = (ext.policy_no if ext and ext.policy_no else None) or state.policy_no
    policy = ctx.catalog.get_policy(policy_no) if policy_no else None
    history = ctx.catalog.get_claim_history(policy_no) if policy_no else []
    lob = state.triage.line_of_business if state.triage else "unknown"
    if lob == "unknown" and policy:
        lob = {"Health Indemnity": "health", "Private Car Package": "motor", "Travel": "travel"}.get(policy.product, "unknown")
    f = ClaimFields(policy_no=policy_no, claimant_name=ext.claimant_name if ext else None,
                    incident_date=ext.incident_date if ext else None,
                    admission_date=ext.admission_date if ext else None,
                    discharge_date=ext.discharge_date if ext else None,
                    items_sum=sum(li.amount for li in ext.line_items) if ext else 0.0,
                    printed_total=ext.printed_total if ext else None)
    ev = evaluate_claim(f, policy, history, lob, state.created_on)
    failed = [r for r in ev.rules if not r.passed]
    slice_ = {"extraction": ext.model_dump(mode="json") if ext else None,
              "policy": policy.model_dump(mode="json") if policy else None,
              "history": [h.model_dump(mode="json") for h in history],
              "rule_results": [r.model_dump() for r in ev.rules]}
    routers, msgs, version = [], [], None
    if policy and ext:
        prompt = load_prompt("claim_checker")
        version = prompt.version
        user = "<document>\n" + json.dumps(slice_, default=str) + "\n</document>"
        res, msgs = ask(ctx, agent="claim_checker", model=QWEN_VISION, prompt=prompt, user=user, schema=AnomalyReport)
        routers.append(res)
        anomaly: AnomalyReport = res.parsed
    else:
        anomaly = AnomalyReport(risk_score=0.5, red_flags=["Cannot check: policy or extraction missing"],
                                explanation="Rules could not run fully; a human must review.")
    result = ClaimCheckResult(rules=ev.rules, risk_score=anomaly.risk_score, red_flags=anomaly.red_flags,
                              explanation=anomaly.explanation, eligible_amount=ev.eligible_amount,
                              remaining_sum_insured=ev.remaining_sum_insured, payable_amount=ev.payable_amount)
    state.checks = result
    return NodeResult(output=result.model_dump(), prompt_version=version, router=routers,
                      input={"slice": slice_, "messages": messages_for_display(msgs)},
                      summary=f"{len(ev.rules)} rules · {len(failed)} failed · risk {anomaly.risk_score:.2f}")
