"""Eval harness: runs one golden case through the SAME executor the app uses.

Why not a separate code path: an eval that bypasses the executor would test something other than
the product. The harness only does what a person would do in the UI: create a run, step until it
stops, and, at the human review, record the decision the case expects (as officer "eval_harness").
Runs are stored with scenario "EVAL" so the dashboard can exclude them from override statistics.
"""
from __future__ import annotations

import io
import re
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from api.agents.base import Ctx
from api.graph import executor
from api.graph.decision import record_decision
from api.graph.scenarios import build_run_from_files

CASES_PATH = Path(__file__).with_name("cases.json")
_TOKEN = re.compile(r"\{(t|ps)([+-]\d+)\}")
STOP = ("awaiting_human", "completed", "failed", "quarantined")
INFRA = re.compile(r"quota|rate.?limit|429|wait|exhaust|unavailable", re.I)


def load_cases() -> list[dict[str, Any]]:
    import json
    return json.loads(CASES_PATH.read_text())


def resolve(obj: Any, today: date, policy_start: date | None, fmt: str) -> Any:
    """Replace {t-12} (today-based) and {ps+10} (policy-start-based) placeholders with formatted dates."""
    if isinstance(obj, str):
        def sub(m: re.Match[str]) -> str:
            base = today if m.group(1) == "t" else policy_start
            if base is None:
                raise ValueError(f"case uses {m.group(0)} but has no known policy start")
            return (base + timedelta(days=int(m.group(2)))).strftime(fmt)
        return _TOKEN.sub(sub, obj)
    if isinstance(obj, list):
        return [resolve(x, today, policy_start, fmt) for x in obj]
    if isinstance(obj, dict):
        return {k: resolve(v, today, policy_start, fmt) for k, v in obj.items()}
    return obj


def _render_files(case: dict[str, Any], today: date, policy_start: date | None) -> list[tuple[str, bytes]]:
    from db.sample_docs import render, render_pdf
    from db.seed_data import DocSpec
    files = []
    for d in resolve(case["docs"], today, policy_start, "%d %b %Y"):
        spec = DocSpec(d["filename"], d["title"], d["issuer"], d["header"], [tuple(i) for i in d["items"]],
                       d["printed_total"], d["footer"])
        if d["pdf"]:
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / d["filename"]
                render_pdf(spec, path)
                files.append((d["filename"], path.read_bytes()))
        else:
            buf = io.BytesIO()
            render(spec).save(buf, format="PNG")
            files.append((d["filename"], buf.getvalue()))
    return files


def snapshot(store: Any, run_id: str) -> dict[str, Any]:
    h = store.get(run_id)
    s = h.state
    llm_agents = sorted({st["agent"] for st in h.steps if st.get("model") or (st.get("logs") or {}).get("by_model")})
    retrieved = []
    for st in h.steps:
        if st["node_id"] == "policy_rag":
            retrieved = list(((st.get("input") or {}).get("slice") or {}).get("retrieved") or [])
    cov = s.coverage
    return {
        "status": h.status, "llm_agents": llm_agents, "flags": list(s.flags),
        "ai_action": s.recommendation.action if s.recommendation else None,
        "payable": s.checks.payable_amount if s.checks else None,
        "extraction": s.extraction.model_dump(mode="json") if s.extraction else None,
        "comms_kind": s.comms.kind if s.comms else None,
        "citations": list(cov.citations) if cov else [],
        "retrieved_clauses": retrieved or list(cov.citations if cov else []),
        "requires_human": s.requires_human,
        "tokens": h.total_tokens, "cost_usd": h.total_cost,
        "latency_ms": sum(int(st.get("latency_ms") or 0) for st in h.steps),
        "llm_calls": sum(sum(v["calls"] for v in ((st.get("logs") or {}).get("by_model") or {}).values()) for st in h.steps),
    }


def run_case(case: dict[str, Any], store: Any, ctx: Ctx, *, sleep=time.sleep) -> tuple[str, dict[str, Any]]:
    """Create and drive one run. Returns (run_id, snapshot)."""
    policy = ctx.catalog.get_policy(case["policy_no"]) if case.get("policy_no") else None
    start = policy.start_date if policy else None
    files = _render_files(case, ctx.today, start)
    state, blobs = build_run_from_files("EVAL", case["channel"], case["message"], files, ctx.today)
    store.create(state, blobs)
    rid = state.run_id
    decided = False
    for _ in range(40):
        r = executor.step(store, rid, ctx)
        if r["status"] == "awaiting_human" and not decided:
            exp = case["expected"]
            h = store.get(rid)
            cap = h.state.checks.payable_amount if h.state.checks else None
            record_decision(store, rid, action=exp.get("final_action", "approve"),
                            note="Eval harness: applying the expected decision for this golden case.",
                            payable_amount=cap if exp.get("final_action") == "approve" else None, officer="eval_harness")
            decided = True
            continue
        if r["status"] in STOP:
            break
    return rid, snapshot(store, rid)


def is_infra_failure(snap: dict[str, Any]) -> bool:
    """A needs_human caused by rate limits is noise, not a quality signal: the runner retries it once."""
    return snap["status"] != "quarantined" and any(INFRA.search(f) for f in snap["flags"])
