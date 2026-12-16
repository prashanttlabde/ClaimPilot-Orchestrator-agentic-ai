"""Comms node: draft the customer message from the HUMAN decision (gpt-oss-20b).

Why: the letter must reflect what the officer decided, not what the AI suggested. The draft
uses placeholders; the server fills them (and unmasks PII) only after the outbound check
passes. Layer 1 is rule-based (no payment wording unless the decision is approve, no raw PII);
layer 2 asks gpt-oss-safeguard-20b to judge the draft against a written policy. Layer 1 is the
hard guarantee, so an unavailable safeguard (3 RPM free tier) is logged, not fatal. Any
violation marks the node needs_human rather than sending anything.
"""
from __future__ import annotations

import json
import re

from api.agents.base import (CommsDraft, Ctx, NodeResult, OutboundMessage, OutboundVerdict, ask, load_prompt,
                             messages_for_display)
from api.graph.state import RunState
from api.llm.models import GPT_OSS_20B, SAFEGUARD
from api.llm.router import CallFailed, QuotaExhausted, ValidationFailed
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
    chk = state.checks
    support = chk is None                         # no claim checks => support question, complaint or document receipt
    if support:
        kind = "support_reply" if state.triage and state.triage.intent != "document_only" else "receipt"
    else:
        kind = KIND[d.action]
    missing = [r.detail for r in chk.rules if not r.passed] if (chk and d and d.action == "request_info") else []
    slice_ = {"kind": kind, "decision": d.model_dump() if d else None, "note": d.note if d else None,
              "claim_no": state.claim_no, "reasons": state.recommendation.reasons if state.recommendation else [],
              "answer": state.coverage.answer if (support and state.coverage) else None,
              "citations": state.coverage.citations if (support and state.coverage) else [],
              "items_to_request": missing}
    prompt = load_prompt("comms")
    res, msgs = ask(ctx, agent="comms", model=GPT_OSS_20B, prompt=prompt, user=json.dumps(slice_), schema=CommsDraft)
    draft: CommsDraft = res.parsed
    text = draft.subject + "\n" + draft.body
    violations = outbound_violations(text, None if support else (d.action if d else None))
    results, sg_logs = [res], []
    if not violations:
        sg = _safeguard(ctx, text, d.action if d else None, kind, support, state)
        if sg is None:
            sg_logs.append("safeguard unavailable: rule-based outbound check still enforced")
        else:
            results.append(sg[0])
            sg_logs.append(f"safeguard: compliant={sg[0].parsed.compliant}")
            violations = [f"safeguard: {v}" for v in sg[0].parsed.violations] if not sg[0].parsed.compliant else []
    if violations:
        return NodeResult(output={"draft": draft.model_dump(), "violations": violations}, status="needs_human",
                          prompt_version=prompt.version, router=results, logs=sg_logs, error="; ".join(violations),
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
                          checks=["no payment wording without approval", "no unmasked PII in draft"]
                          + (["safeguard model: compliant"] if len(results) > 1 else []))
    state.comms = msg
    return NodeResult(output=msg.model_dump(), prompt_version=prompt.version, router=results, logs=sg_logs,
                      input={"slice": slice_, "messages": messages_for_display(msgs)},
                      summary=f"{kind} drafted · outbound check passed")


def _safeguard(ctx: Ctx, text: str, action: str | None, kind: str, support: bool, state: RunState):
    """Second outbound layer. Returns (RouterResult, messages) or None when the model is unavailable."""
    prompt = load_prompt("safeguard")
    payload = {"decision": action or ("n/a (support reply)" if support else None), "kind": kind,
               "clauses_cited": state.coverage.citations if (support and state.coverage) else []}
    user = f"{json.dumps(payload)}\n<draft>\n{text}\n</draft>"
    try:
        return ask(ctx, agent="safeguard", model=SAFEGUARD, prompt=prompt, user=user, schema=OutboundVerdict)
    except (QuotaExhausted, CallFailed, ValidationFailed):
        return None
