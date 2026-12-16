"""Observability queries (UI_UX §6). Every number on /observability comes from these SQL aggregates.

Why SQL and not Python loops: the data is small but the dashboard must stay one round trip per
panel on Neon (about 0.5 s each from India), so aggregation happens in the database. Eval runs
(scenario 'EVAL') count towards tokens/latency/cost, but are excluded from the human override
rate because the harness decides automatically and would distort it.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from api.llm.models import MODELS


def _rows(conn: Any, sql: str, params: tuple = ()) -> list[tuple]:
    return conn.execute(sql, params).fetchall()


def collect() -> dict[str, Any]:
    from api.db import get_conn
    today = datetime.now(timezone.utc).date()
    with get_conn() as c:
        usage = {m: (r, t) for m, r, t in _rows(c, "SELECT model, requests, tokens FROM model_usage WHERE day=%s", (today,))}
        meters = [{"model": m, "requests": usage.get(m, (0, 0))[0], "tokens": usage.get(m, (0, 0))[1],
                   "rpd": s.rpd, "tpd": s.tpd} for m, s in MODELS.items()]

        latency = [{"node": n, "p50": int(p50), "p95": int(p95), "n": cnt} for n, p50, p95, cnt in _rows(
            c, "SELECT node_id, percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms), "
               "percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms), count(*) "
               "FROM run_steps WHERE latency_ms > 0 AND status IN ('done','needs_human') GROUP BY node_id ORDER BY 2 DESC")]

        per_run = [{"run_id": str(r), "at": a.isoformat(), "tokens": t, "cost": float(k), "scenario": s} for r, a, t, k, s in _rows(
            c, "SELECT id, created_at, total_tokens, total_cost_usd, scenario FROM runs WHERE total_tokens > 0 "
               "ORDER BY created_at DESC LIMIT 40")][::-1]
        daily = [{"day": str(d), "runs": n, "tokens": int(t or 0), "cost": float(k or 0)} for d, n, t, k in _rows(
            c, "SELECT created_at::date, count(*), sum(total_tokens), sum(total_cost_usd) FROM runs "
               "WHERE created_at > now() - interval '14 days' GROUP BY 1 ORDER BY 1")]
        calls = _rows(c, "SELECT count(DISTINCT s.run_id), "
                         "coalesce(sum((SELECT coalesce(sum((e.value->>'calls')::int),0) FROM jsonb_each(s.logs->'by_model') e)),0) "
                         "FROM run_steps s WHERE s.logs ? 'by_model'")[0]

        dec = _rows(c, "SELECT count(*), count(*) FILTER (WHERE d.overridden) FROM decisions d JOIN runs r ON r.id=d.run_id "
                       "WHERE r.scenario <> 'EVAL'")[0]
        reasons = [{"note": n, "count": k} for n, k in _rows(
            c, "SELECT d.note, count(*) FROM decisions d JOIN runs r ON r.id=d.run_id WHERE d.overridden AND r.scenario <> 'EVAL' "
               "AND d.note IS NOT NULL GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 5")]

        fallbacks = [{"requested": rq, "used": used, "count": k} for rq, used, k in _rows(
            c, "SELECT s.logs->'attempts'->0->>'model', s.model, count(*) FROM run_steps s "
               "WHERE s.fallback_used AND s.model IS NOT NULL GROUP BY 1, 2 ORDER BY 3 DESC")]
        total_llm_steps = _rows(c, "SELECT count(*) FROM run_steps WHERE model IS NOT NULL")[0][0]

        ev_hist = [{"eval_run_id": str(i), "at": a.isoformat(), "passed": p, "total": t} for i, a, p, t in _rows(
            c, "SELECT eval_run_id, max(created_at), count(*) FILTER (WHERE passed), count(*) FROM eval_results "
               "GROUP BY eval_run_id ORDER BY 2 DESC LIMIT 10")][::-1]
        latest = ev_hist[-1]["eval_run_id"] if ev_hist else None
        ev_cases = [{"id": cid, "name": n, "type": ty, "passed": p, "tokens": t, "latency_ms": lat, "run_id": sc.get("run_id"),
                     "failed": [k for k, v in (sc.get("checks") or {}).items() if not v],
                     "rerun_of": sc.get("rerun_of")} for cid, n, ty, p, t, lat, sc in _rows(
            c, "SELECT r.id, k.name, k.scenario, r.passed, r.tokens, r.latency_ms, r.scores FROM eval_results r "
               "JOIN eval_cases k ON k.id = r.case_id WHERE r.eval_run_id=%s ORDER BY r.id", (latest,))] if latest else []

    by_type: dict[str, dict[str, int]] = {}
    for e in ev_cases:
        t = by_type.setdefault(e["type"], {"passed": 0, "total": 0})
        t["total"] += 1
        t["passed"] += int(e["passed"])
    runs_n, llm_calls = calls
    return {
        "as_of": datetime.now(timezone.utc).isoformat(), "day": str(today),
        "meters": meters, "latency": latency, "per_run": per_run, "daily": daily,
        "avg_llm_calls_per_run": round(llm_calls / runs_n, 1) if runs_n else None,
        "avg_tokens_per_run": round(sum(r["tokens"] for r in per_run) / len(per_run)) if per_run else None,
        "overrides": {"decisions": dec[0], "overridden": dec[1], "reasons": reasons},
        "fallbacks": {"events": fallbacks, "total": sum(f["count"] for f in fallbacks), "llm_steps": total_llm_steps},
        "evals": {"history": ev_hist, "cases": ev_cases, "by_type": by_type},
    }
