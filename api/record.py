"""Admin CLI: mark the best existing run of each demo scenario as its recording (no model calls).

Usage: python -m api.record            # pick and mark one recording per scenario A-D
       python -m api.record --list     # show current recordings
Picks the newest finished run that used the scenario's default message, had no escalation flags,
and (for A/B) has a recorded human decision. Re-running replaces the previous recording.
"""
from __future__ import annotations

import sys

from dotenv import load_dotenv

from api.graph.scenarios import SCENARIOS


def main(argv: list[str]) -> int:
    load_dotenv(".env.local")
    from api.db import get_conn
    with get_conn() as c:
        if "--list" not in argv:
            for key, sc in SCENARIOS.items():
                row = c.execute(
                    "SELECT r.id FROM runs r WHERE r.scenario=%s AND r.status IN ('completed','quarantined') "
                    "AND r.state->>'customer_message' = %s AND jsonb_array_length(r.state->'flags') = 0 "
                    "AND (r.status='quarantined' OR %s = 'D' OR EXISTS (SELECT 1 FROM decisions d WHERE d.run_id=r.id)) "
                    "ORDER BY r.created_at DESC LIMIT 1", (key, sc["message"], key)).fetchone()
                if not row:
                    print(f"scenario {key}: no clean finished run found; run it once in the app first")
                    continue
                c.execute("UPDATE runs SET is_recording=false WHERE scenario=%s AND is_recording", (key,))
                c.execute("UPDATE runs SET is_recording=true WHERE id=%s", (row[0],))
        rows = c.execute("SELECT scenario, id, status, state->>'claim_no', total_tokens FROM runs WHERE is_recording ORDER BY scenario").fetchall()
    for s, i, st, cn, t in rows:
        print(f"recording {s}: {i}  {st:<12} {cn}  {t} tokens")
    return 0 if len(rows) == len(SCENARIOS) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
