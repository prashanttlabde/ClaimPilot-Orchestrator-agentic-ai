"""Runs migrate + seed + the M1 acceptance query against a real Postgres.
Skipped unless DATABASE_URL is set (Neon, or a local throwaway Postgres)."""
import os

import pytest

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


def test_migrate_seed_and_clause_search():
    from api.db import get_conn
    from db.migrate import migrate
    from db.seed import seed

    migrate()
    migrate()  # idempotent: second run applies nothing
    counts = seed()
    assert counts["clauses"] == 45
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT clause_no FROM policy_clauses "
            "WHERE tsv @@ websearch_to_tsquery('english', 'cataract waiting period') "
            "AND product = 'Health Indemnity'").fetchall()
        assert ("4.2",) in rows
        n_pol = conn.execute("SELECT count(*) FROM policies WHERE start_date = current_date - 20").fetchone()[0]
        assert n_pol == 1
