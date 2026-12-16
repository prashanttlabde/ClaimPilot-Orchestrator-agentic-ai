"""Apply db/migrations/*.sql in order, once each.

Why hand-rolled: the project rule is plain SQL with no ORM, and ~25 lines
here replace a migration framework. Applied filenames are recorded in
schema_migrations; each file runs in its own transaction, so a failure leaves
the database at the last good migration.

Usage: python -m db.migrate
"""
from pathlib import Path

from api.db import get_conn

MIGRATIONS = Path(__file__).parent / "migrations"


def migrate() -> list[str]:
    applied_now: list[str] = []
    with get_conn() as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations "
            "(name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
        )
        done = {r[0] for r in conn.execute("SELECT name FROM schema_migrations")}
    for path in sorted(MIGRATIONS.glob("*.sql")):
        if path.name in done:
            continue
        with get_conn() as conn, conn.transaction():     # file + bookkeeping row commit together
            conn.execute(path.read_text())
            conn.execute("INSERT INTO schema_migrations (name) VALUES (%s)", (path.name,))
        applied_now.append(path.name)
    return applied_now


if __name__ == "__main__":
    ran = migrate()
    print("applied:", ", ".join(ran) if ran else "nothing (already up to date)")
