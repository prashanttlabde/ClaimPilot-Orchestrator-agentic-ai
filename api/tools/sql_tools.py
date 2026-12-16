"""SQL tools: the only way agents read policy data.

Why a class behind the `Catalog` protocol: agents depend on three read-only functions
(get_policy, get_claim_history, search_clauses), so tests inject a fake and production
uses Postgres. Nothing here can write, so no agent can change a claim (rule 2).
"""
from __future__ import annotations

import re

from api.db import get_conn
from api.tools.rules import ClaimRecord, PolicyRecord


def or_query(text: str) -> str:
    """Natural-language question -> 'a or b or c'. websearch_to_tsquery ANDs plain words, which
    returns nothing for a full sentence; OR plus ts_rank_cd ranking finds the best clauses."""
    return " or ".join(re.findall(r"[A-Za-z]{3,}", text))


class PgCatalog:
    def get_policy(self, policy_no: str) -> PolicyRecord | None:
        with get_conn() as c:
            r = c.execute("SELECT policy_no, product, holder_name, sum_insured, start_date, end_date, "
                          "waiting_period_days, deductible, status FROM policies WHERE policy_no=%s",
                          (policy_no,)).fetchone()
        if not r:
            return None
        return PolicyRecord(policy_no=r[0], product=r[1], holder_name=r[2], sum_insured=float(r[3]),
                            start_date=r[4], end_date=r[5], waiting_period_days=r[6],
                            deductible=float(r[7]), status=r[8])

    def get_claim_history(self, policy_no: str) -> list[ClaimRecord]:
        with get_conn() as c:
            rows = c.execute("SELECT cl.claim_no, cl.incident_date, cl.amount_claimed, cl.status FROM claims cl "
                             "JOIN policies p ON p.id = cl.policy_id WHERE p.policy_no=%s ORDER BY cl.incident_date",
                             (policy_no,)).fetchall()
        return [ClaimRecord(claim_no=r[0], incident_date=r[1], amount_claimed=float(r[2]), status=r[3]) for r in rows]

    def search_clauses(self, query: str, product: str | None, k: int = 5) -> list[dict]:
        q = or_query(query)
        if not q:
            return []
        with get_conn() as c:
            rows = c.execute(
                "SELECT clause_no, title, body, product FROM policy_clauses, "
                "websearch_to_tsquery('english', %s) AS q WHERE tsv @@ q AND (%s::text IS NULL OR product = %s) "
                "ORDER BY ts_rank_cd(tsv, q) DESC, clause_no LIMIT %s", (q, product, product, k)).fetchall()
        return [{"clause_no": r[0], "title": r[1], "body": r[2], "product": r[3]} for r in rows]


class PgDocStore:
    def load(self, doc_id: str) -> bytes:
        with get_conn() as c:
            row = c.execute("SELECT bytes FROM documents WHERE id=%s", (doc_id,)).fetchone()
        if not row:
            raise KeyError(doc_id)
        return bytes(row[0])
