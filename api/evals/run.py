"""Eval runner: `python -m api.evals.run [--only id,id] [--min-pass 10]`.

Runs the golden cases through the real executor with real Groq calls and the Neon database,
scores them (scorers.py), writes `eval_results`, and prints a table. Budget: one full run is
roughly 100 LLM calls and 100K tokens, about half of the free daily token cap, so run it once a day.
The cases are upserted into `eval_cases` so the dashboard can group results by case type.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from datetime import date

from dotenv import load_dotenv

from api.evals.harness import is_infra_failure, load_cases, run_case
from api.evals.scorers import score_case


def _ctx():
    from api.agents.base import Ctx
    from api.llm.router import get_router
    from api.tools.sql_tools import PgCatalog, PgDocStore
    return Ctx(router=get_router(), catalog=PgCatalog(), docs=PgDocStore(), today=date.today())


def _preflight(ctx) -> None:
    """The seed's dates are relative to the day it ran; warn when it is stale enough to distort cases."""
    p = ctx.catalog.get_policy("HI-1001")
    if p is None:
        sys.exit("Database has no seed data. Run: python -m db.seed")
    drift = abs(((ctx.today - p.start_date).days) - 400)
    if drift > 5:
        print(f"WARNING: seed data is {drift} days old; duplicate/waiting-period cases may misbehave. Re-run: python -m db.seed\n")


def _upsert_cases(cases) -> dict[str, int]:
    from api.db import get_conn
    ids = {}
    with get_conn() as c:
        for k in cases:
            row = c.execute("INSERT INTO eval_cases (name, scenario, input, expected) VALUES (%s,%s,%s::jsonb,%s::jsonb) "
                            "ON CONFLICT (name) DO UPDATE SET scenario=EXCLUDED.scenario, input=EXCLUDED.input, "
                            "expected=EXCLUDED.expected RETURNING id",
                            (k["name"], k["type"], json.dumps({"message": k["message"], "channel": k["channel"],
                                                               "policy_no": k.get("policy_no"), "docs": len(k["docs"])}),
                             json.dumps(k["expected"]))).fetchone()
            ids[k["name"]] = row[0]
    return ids


def main(argv: list[str] | None = None) -> int:
    load_dotenv(".env.local")
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--only", help="comma-separated case ids or names")
    ap.add_argument("--into", help="eval_run_id to add these cases to, replacing their earlier results (re-run of failures)")
    ap.add_argument("--min-pass", type=int, default=10, help="exit non-zero below this many passing cases")
    args = ap.parse_args(argv)

    from api.db import get_conn
    from api.graph.store import PgRunStore
    ctx, store = _ctx(), PgRunStore()
    _preflight(ctx)
    cases = load_cases()
    if args.only:
        want = set(args.only.split(","))
        cases = [c for c in cases if c["id"] in want or c["name"] in want]
    case_ids, eval_run_id, rows = _upsert_cases(cases), args.into or str(uuid.uuid4()), []
    previous: dict[str, dict] = {}
    if args.into:                       # keep what the first attempt said, so a re-run never hides a failure
        with get_conn() as c:
            for name, passed, sc in c.execute("SELECT k.name, r.passed, r.scores FROM eval_results r JOIN eval_cases k ON k.id=r.case_id "
                                              "WHERE r.eval_run_id=%s", (eval_run_id,)).fetchall():
                previous[name] = {"passed": passed, "failed_checks": [k for k, v in (sc.get("checks") or {}).items() if not v],
                                  "run_id": sc.get("run_id")}

    print(f"eval run {eval_run_id} · {len(cases)} cases\n")
    for case in cases:
        t0 = time.monotonic()
        rid, snap = run_case(case, store, ctx)
        retried = False
        if is_infra_failure(snap):
            print(f"  {case['id']}: rate-limited, waiting 65 s and retrying once")
            time.sleep(65)
            rid, snap = run_case(case, store, ctx)
            retried = True
        res = score_case(case, snap)
        res["scores"].update({"run_id": rid, "retried": retried, "cost_usd": snap["cost_usd"], "llm_calls": snap["llm_calls"],
                              "flags": snap["flags"]})
        if case["name"] in previous:
            res["scores"]["rerun_of"] = previous[case["name"]]
        with get_conn() as c:
            if args.into:
                c.execute("DELETE FROM eval_results WHERE eval_run_id=%s AND case_id=%s", (eval_run_id, case_ids[case["name"]]))
            c.execute("INSERT INTO eval_results (eval_run_id, case_id, passed, scores, tokens, latency_ms) VALUES (%s,%s,%s,%s::jsonb,%s,%s)",
                      (eval_run_id, case_ids[case["name"]], res["passed"], json.dumps(res["scores"]), snap["tokens"], snap["latency_ms"]))
        failed = [k for k, v in res["scores"]["checks"].items() if not v]
        rows.append((case, res, snap, failed, time.monotonic() - t0))
        print(f"  {'PASS' if res['passed'] else 'FAIL'}  {case['id']:<12} {snap['status']:<12} tokens {snap['tokens']:>6}  "
              f"{snap['llm_calls']:>2} calls  {rows[-1][4]:>5.1f}s" + (f"  failed: {', '.join(failed)}" if failed else ""))

    passed = sum(1 for _, r, *_ in rows if r["passed"])
    print(f"\n{'case':<40}{'type':<14}{'result':<8}{'tokens':>8}{'latency':>10}{'shadow $':>10}")
    for case, res, snap, failed, _ in rows:
        print(f"{case['name']:<40}{case['type']:<14}{'pass' if res['passed'] else 'FAIL':<8}{snap['tokens']:>8}"
              f"{snap['latency_ms'] / 1000:>9.1f}s{snap['cost_usd']:>10.4f}")
        for f in failed:
            print(f"    - {f}: {json.dumps(res['scores'].get(f.replace('decision_agreement', 'ai_action').replace('payable_exact', 'payable'), ''), default=str)[:160]}")
    print(f"\npass rate: {passed}/{len(rows)}")
    return 0 if passed >= min(args.min_pass, len(rows)) else 1


if __name__ == "__main__":
    sys.exit(main())
