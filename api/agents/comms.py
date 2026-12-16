"""Comms node: draft the customer message from the HUMAN decision (gpt-oss-20b).

Why: the letter must reflect what the officer decided, not what the AI suggested. The draft
uses placeholders; the server fills them (and unmasks PII) only after the outbound check
passes. The check is rule-based: no payment wording unless the decision is approve, and no
raw PII. Any violation marks the node needs_human rather than sending anything.
"""
from __future__ import annotations

import json
import re

from api.agents.base import CommsDraft, Ctx, NodeResult, OutboundMessage, ask, load_prompt, messages_for_display
from api.graph.state import RunState
from api.llm.models import GPT_OSS_20B
from api.tools.pii import contains_pii, unmask

_PROMISE = re.compile(r"\b(approved|will be paid|payment (of|will)|settle(d|ment) (of|amount)|we (will )?pay)\b", re.I)
KIND = {"approve": "settlement_letter", "reject": "rejection_letter", "request_info": "document_request"}


def outbound_violations(text: str, action: str | None) -> list[str]:
    v = []
    if action != "approve" and _PROMISE.search(text):
        v.append("payment/approval wording without an approve decision")
    if contains_pii(text):
        v.append("unmasked PII in the draft")
    return v


def run(state: RunState, ctx: Ctx) -> NodeResult:
    d = state.decision
    support = d is None
    if support:
        kind = "support_reply" if state.triage and state.triage.intent != "document_only" else "receipt"
    else:
        kind = KIND[d.action]
    chk = state.checks
    missing = [r.detail for r in chk.rules if not r.passed] if (chk and d and d.action == "request_info") else []
    slice_ = {"kind": kind, "decision": d.model_dump() if d else None, "note": d.note if d else None,
              "claim_no": state.claim_no, "reasons": state.recommendation.reasons if state.recommendation else [],
              "answer": state.coverage.answer if (support and state.coverage) else None,
              "citations": state.coverage.citations if (support and state.coverage) else [],
              "items_to_request": missing}
    prompt = load_prompt("comms")
    res, msgs = ask(ctx, agent="comms", model=GPT_OSS_20B, prompt=prompt, user=json.dumps(slice_), schema=CommsDraft)
    draft: CommsDraft = res.parsed
    violations = outbound_violations(draft.subject + "\n" + draft.body, d.action if d else None)
    if violations:
        return NodeResult(output={"draft": draft.model_dump(), "violations": violations}, status="needs_human",
                          prompt_version=prompt.version, router=[res], error="; ".join(violations),
                          input={"slice": slice_, "messages": messages_for_display(msgs)},
                          summary="outbound check FAILED: " + "; ".join(violations))
    policy = ctx.catalog.get_policy(state.extraction.policy_no) if (state.extraction and state.extraction.policy_no) else None
    fills = {"<CUSTOMER_NAME>": policy.holder_name if policy else "Customer", "<CLAIM_NO>": state.claim_no,
             "<PAYABLE_AMOUNT>": f"₹{(d.payable_amount or 0):,.0f}" if d else ""}

    def fill(t: str) -> str:
        t = t.replace("₹<PAYABLE_AMOUNT>", "<PAYABLE_AMOUNT>")      # the placeholder already carries the ₹ sign
        for k, v in fills.items():
            t = t.replace(k, v)
        return unmask(t, state.pii_map)            # server-side unmask, only in the final letter

    msg = OutboundMessage(kind=kind, subject=fill(draft.subject), body=fill(draft.body),
                          checks=["no payment wording without approval", "no unmasked PII in draft"])
    state.comms = msg
    return NodeResult(output=msg.model_dump(), prompt_version=prompt.version, router=[res],
                      input={"slice": slice_, "messages": messages_for_display(msgs)},
                      summary=f"{kind} drafted · outbound check passed")
