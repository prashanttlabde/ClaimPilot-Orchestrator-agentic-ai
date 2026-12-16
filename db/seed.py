"""Load synthetic data into Neon and render the sample documents.

Why truncate-and-reload: the seed is deterministic and owns only the catalogue
tables (customers, policies, clauses, past claims), so rerunning it is always
safe and resets dates relative to today. It never touches runs or run_steps.
Usage: python -m db.seed
"""
from datetime import date, timedelta

from api.db import get_conn
from db.sample_docs import generate
from db.seed_data import CLAUSES, CUSTOMERS, PAST_CLAIMS, POLICIES


def seed(today: date | None = None) -> dict[str, int]:
    today = today or date.today()
    with get_conn() as conn, conn.transaction():
        conn.execute("TRUNCATE claims, policies, customers, policy_clauses RESTART IDENTITY CASCADE")
        cust_id = {}
        for c in CUSTOMERS:
            cust_id[c.name] = conn.execute(
                "INSERT INTO customers (name, email_masked, phone_masked, city) "
                "VALUES (%s,%s,%s,%s) RETURNING id",
                (c.name, c.email_masked, c.phone_masked, c.city)).fetchone()[0]
        pol_id = {}
        for p in POLICIES:
            pol_id[p.policy_no] = conn.execute(
                "INSERT INTO policies (policy_no, product, holder_name, sum_insured, start_date, "
                "end_date, waiting_period_days, deductible, status, customer_id) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                (p.policy_no, p.product, p.customer, p.sum_insured,
                 today + timedelta(days=p.start_offset), today + timedelta(days=p.end_offset),
                 p.waiting_period_days, p.deductible, p.status, cust_id[p.customer])).fetchone()[0]
        for product, rows in CLAUSES.items():
            for clause_no, title, body in rows:   # trigger fills tsv
                conn.execute(
                    "INSERT INTO policy_clauses (product, clause_no, title, body) VALUES (%s,%s,%s,%s)",
                    (product, clause_no, title, body))
        for c in PAST_CLAIMS:
            conn.execute(
                "INSERT INTO claims (claim_no, policy_id, type, incident_date, amount_claimed, status) "
                "VALUES (%s,%s,%s,%s,%s,%s)",
                (c.claim_no, pol_id[c.policy_no], c.type,
                 today + timedelta(days=c.incident_offset), c.amount, c.status))
    generate(today)
    return {"customers": len(CUSTOMERS), "policies": len(POLICIES),
            "clauses": sum(len(v) for v in CLAUSES.values()), "claims": len(PAST_CLAIMS), "docs": 5}


if __name__ == "__main__":
    print(seed())
