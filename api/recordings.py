"""Recorded runs (Replay mode) and the live-quota check that decides whether to recommend Replay.

Why: a public demo must survive a 429 or an exhausted daily quota (ARCHITECTURE §4). A recording is
a normal completed run flagged `is_recording`; Replay re-plays its stored steps in the browser with
the original timings, so it costs no model calls. Only the admin CLI (api/record.py) sets the flag.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from api.llm.models import GPT_OSS_120B, GPT_OSS_20B, MODELS, QWEN_VISION

CHAT_MODELS = (GPT_OSS_120B, GPT_OSS_20B, QWEN_VISION)
NEARLY_FULL = 0.98


def live_available(usage: dict[str, tuple[int, int]]) -> bool:
    """Live mode needs at least two of the three chat models with headroom (the others fall back to them)."""
    full = [m for m in CHAT_MODELS if usage.get(m, (0, 0))[0] >= MODELS[m].rpd * NEARLY_FULL
            or usage.get(m, (0, 0))[1] >= MODELS[m].tpd * NEARLY_FULL]
    return len(full) < 2


def status() -> dict[str, Any]:
    from api.db import get_conn
    today = datetime.now(timezone.utc).date()
    with get_conn() as c:
        usage = {m: (r, t) for m, r, t in c.execute("SELECT model, requests, tokens FROM model_usage WHERE day=%s", (today,)).fetchall()}
        recs = c.execute("SELECT id, scenario, status, state->>'claim_no', created_at FROM runs WHERE is_recording "
                         "ORDER BY scenario").fetchall()
        steps = dict(c.execute("SELECT run_id, count(*) FROM run_steps WHERE run_id IN (SELECT id FROM runs WHERE is_recording) "
                               "GROUP BY run_id").fetchall())
    return {"live_available": live_available(usage),
            "recordings": [{"run_id": str(i), "scenario": s, "status": st, "claim_no": cn, "recorded_at": a.isoformat(),
                            "steps": steps.get(i, 0)} for i, s, st, cn, a in recs]}
