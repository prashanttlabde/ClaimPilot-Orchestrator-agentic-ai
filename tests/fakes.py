"""Test doubles: a scripted router and an in-memory catalog built from the real seed data."""
from __future__ import annotations

import json
import re
from datetime import date, timedelta

from api.llm.router import Attempt, Headroom, RouterResult
from db.seed_data import CLAUSES, PAST_CLAIMS, POLICIES
from api.tools.rules import ClaimRecord, PolicyRecord

TODAY = date.today()
D = lambda off: (TODAY + timedelta(days=off)).isoformat()  # noqa: E731


class FakeCatalog:
    def __init__(self) -> None:
        self.today = TODAY

    def get_policy(self, policy_no):
        p = next((p for p in POLICIES if p.policy_no == policy_no), None)
        if not p:
            return None
        return PolicyRecord(policy_no=p.policy_no, product=p.product, holder_name=p.customer, sum_insured=p.sum_insured,
                            start_date=TODAY + timedelta(days=p.start_offset), end_date=TODAY + timedelta(days=p.end_offset),
                            waiting_period_days=p.waiting_period_days, deductible=p.deductible, status=p.status)

    def get_claim_history(self, policy_no):
        return [ClaimRecord(claim_no=c.claim_no, incident_date=TODAY + timedelta(days=c.incident_offset),
                            amount_claimed=c.amount, status=c.status) for c in PAST_CLAIMS if c.policy_no == policy_no]

    def search_clauses(self, query, product, k=5):
        words = {w.lower() for w in re.findall(r"[A-Za-z]{3,}", query)}
        rows = []
        for prod, cl in CLAUSES.items():
            if product and prod != product:
                continue
            for no, title, body in cl:
                score = sum(1 for w in words if w in (title + " " + body).lower())
                if score:
                    rows.append((score, {"clause_no": no, "title": title, "body": body, "product": prod}))
        return [r for _, r in sorted(rows, key=lambda x: -x[0])[:k]]


def result(text: str, parsed=None, model="fake", tool_calls=None) -> RouterResult:
    return RouterResult(text=text, model_used=model, requested_model=model, fallback_used=False, prompt_tokens=100,
                        completion_tokens=50, latency_ms=5, cost_usd=0.0001, attempts=[Attempt(model, "ok")],
                        headroom=Headroom(), parsed=parsed, tool_calls=tool_calls)


class FakeRouter:
    """Returns scripted JSON per agent name; validates it against the real schema like the router does."""

    def __init__(self, fixtures: dict[str, dict], guard_score: str = "0.0003") -> None:
        self.fixtures, self.guard_score, self.calls = fixtures, guard_score, []

    def call(self, *, agent, model, messages, max_tokens, schema=None, tools=None, images=0, **kw):
        self.calls.append({"agent": agent, "model": model, "images": images, "tools": bool(tools), "max_tokens": max_tokens})
        if agent == "safeguard" and agent not in self.fixtures:
            data = {"compliant": True, "violations": []}
            return result(json.dumps(data), parsed=schema.model_validate(data), model=model)
        if agent == "guard":
            return result(self.guard_score, model=model)
        if agent == "policy_rag" and schema is None:       # round 1: model "forgets" to call the tool
            return result("", model=model)
        data = dict(self.fixtures[agent])
        if agent == "policy_rag":                          # cite the first retrieved clause
            m = re.search(r'"clause_no": "(\d\.\d)"', messages[-1]["content"])
            data["citations"] = [m.group(1)] if m else []
        parsed = schema.model_validate(data) if schema else None
        return result(json.dumps(data), parsed=parsed, model=model)
