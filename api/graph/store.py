"""Run persistence behind a tiny interface.

Why: the executor must be testable without a database, and one-node-per-request needs a
row lock so two browser tabs can't step the same run at once. `locked()` yields a handle
whose state/status the executor mutates; the Postgres version holds `SELECT ... FOR UPDATE
NOWAIT` for the duration and writes everything back on exit.
"""
from __future__ import annotations

import json
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterator

from api.graph.state import RunState


class RunNotFound(KeyError):
    pass


class RunBusy(Exception):
    """Another request is already stepping this run."""


@dataclass
class Handle:
    id: str
    status: str
    intent: str | None
    state: RunState
    steps: list[dict[str, Any]] = field(default_factory=list)
    decisions: list[dict[str, Any]] = field(default_factory=list)
    total_tokens: int = 0
    total_cost: float = 0.0
    is_recording: bool = False
    _sink: Any = None                      # Postgres connection, or None for memory

    def add_step(self, row: dict[str, Any]) -> None:
        self.steps.append(row)
        if self._sink is not None:
            _insert_step(self._sink, self.id, row)


    def add_decision(self, row: dict[str, Any]) -> int:
        """Persist the officer's decision; returns the audit id shown in the UI toast."""
        self.decisions.append(row)
        if self._sink is None:
            return len(self.decisions)
        return self._sink.execute(
            "INSERT INTO decisions (run_id, officer, ai_recommendation, action, note, overridden) "
            "VALUES (%s,%s,%s,%s,%s,%s) RETURNING id",
            (self.id, row["officer"], row["ai_recommendation"], row["action"], row["note"], row["overridden"])).fetchone()[0]


def inbox_row(run_id: str, status: str, state: RunState, created: Any) -> dict[str, Any]:
    rec = state.recommendation
    return {"run_id": run_id, "claim_no": state.claim_no, "scenario": state.scenario, "created_at": str(created),
            "recommendation": rec.model_dump() if rec else None, "flags": state.flags}


def _insert_step(conn: Any, run_id: str, r: dict[str, Any]) -> None:
    conn.execute(
        "INSERT INTO run_steps (run_id, node_id, agent, model, prompt_version, status, input, output, "
        "prompt_tokens, completion_tokens, latency_ms, cost_usd, fallback_used, error, summary, logs, headroom) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb)",
        (run_id, r["node_id"], r["agent"], r.get("model"), r.get("prompt_version"), r["status"],
         json.dumps(r.get("input"), default=str), json.dumps(r.get("output"), default=str),
         r.get("prompt_tokens", 0), r.get("completion_tokens", 0), r.get("latency_ms", 0), r.get("cost_usd", 0),
         r.get("fallback_used", False), r.get("error"), r.get("summary"),
         json.dumps(r.get("logs"), default=str), json.dumps(r.get("headroom"), default=str)))


class MemoryRunStore:
    """Used by tests; also implements DocStore so agents can load document bytes."""
    def __init__(self) -> None:
        self.runs: dict[str, Handle] = {}
        self.blobs: dict[str, bytes] = {}

    def create(self, state: RunState, docs: dict[str, dict[str, Any]]) -> None:
        self.runs[state.run_id] = Handle(state.run_id, "created", None, state.model_copy(deep=True))
        self.blobs.update({k: v["bytes"] for k, v in docs.items()})

    def load(self, doc_id: str) -> bytes:
        return self.blobs[doc_id]

    @contextmanager
    def locked(self, run_id: str) -> Iterator[Handle]:
        if run_id not in self.runs:
            raise RunNotFound(run_id)
        yield self.runs[run_id]

    def get(self, run_id: str) -> Handle:
        if run_id not in self.runs:
            raise RunNotFound(run_id)
        return self.runs[run_id]

    def list_awaiting(self) -> list[dict[str, Any]]:
        return [inbox_row(h.id, h.status, h.state, "") for h in self.runs.values() if h.status == "awaiting_human"]

    def get_document(self, run_id: str, doc_id: str) -> tuple[bytes, str, str]:
        ref = next((d for d in self.get(run_id).state.documents if d.doc_id == doc_id), None)
        if ref is None:
            raise RunNotFound(doc_id)
        return self.blobs[doc_id], ref.mime, ref.filename


class PgRunStore:
    def create(self, state: RunState, docs: dict[str, dict[str, Any]]) -> None:
        from api.db import get_conn
        with get_conn() as c, c.transaction():
            c.execute("INSERT INTO runs (id, scenario, status, state, plan) VALUES (%s,%s,'created',%s::jsonb,%s::jsonb)",
                      (state.run_id, state.scenario, state.model_dump_json(), json.dumps(state.plan)))
            for doc_id, d in docs.items():
                c.execute("INSERT INTO documents (id, run_id, filename, mime, bytes, sha256, pages, text_extracted) "
                          "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                          (doc_id, state.run_id, d["filename"], d["mime"], d["bytes"], d["sha256"], d["pages"], d["text"]))

    @contextmanager
    def locked(self, run_id: str) -> Iterator[Handle]:
        import psycopg
        from api.db import get_conn
        with get_conn() as c, c.transaction():
            try:
                row = c.execute("SELECT status, intent, state, total_tokens, total_cost_usd FROM runs "
                                "WHERE id=%s FOR UPDATE NOWAIT", (run_id,)).fetchone()
            except psycopg.errors.LockNotAvailable as e:
                raise RunBusy(run_id) from e
            if not row:
                raise RunNotFound(run_id)
            h = Handle(run_id, row[0], row[1], RunState.model_validate(row[2]), total_tokens=row[3],
                       total_cost=float(row[4]), _sink=c)
            yield h
            done = h.status in ("completed", "failed", "quarantined")
            c.execute("UPDATE runs SET status=%s, intent=%s, state=%s::jsonb, plan=%s::jsonb, total_tokens=%s, "
                      "total_cost_usd=%s, completed_at = CASE WHEN %s THEN %s ELSE completed_at END WHERE id=%s",
                      (h.status, h.intent, h.state.model_dump_json(), json.dumps(h.state.plan), h.total_tokens,
                       h.total_cost, done, datetime.now(timezone.utc), run_id))

    def get(self, run_id: str) -> Handle:
        from api.db import get_conn
        with get_conn() as c:
            row = c.execute("SELECT status, intent, state, total_tokens, total_cost_usd, is_recording FROM runs WHERE id=%s",
                            (run_id,)).fetchone()
            if not row:
                raise RunNotFound(run_id)
            cols = ("node_id", "agent", "model", "prompt_version", "status", "input", "output", "prompt_tokens",
                    "completion_tokens", "latency_ms", "cost_usd", "fallback_used", "error", "summary", "logs", "headroom")
            steps = c.execute(f"SELECT {', '.join(cols)} FROM run_steps WHERE run_id=%s ORDER BY id", (run_id,)).fetchall()
        h = Handle(run_id, row[0], row[1], RunState.model_validate(row[2]), total_tokens=row[3], total_cost=float(row[4]),
                   is_recording=row[5])
        h.steps = [{k: (float(v) if k == "cost_usd" else v) for k, v in zip(cols, s)} for s in steps]
        return h

    def list_awaiting(self) -> list[dict[str, Any]]:
        from api.db import get_conn
        with get_conn() as c:
            rows = c.execute("SELECT id, status, state, created_at FROM runs WHERE status='awaiting_human' "
                             "ORDER BY created_at DESC LIMIT 50").fetchall()
        return [inbox_row(str(r[0]), r[1], RunState.model_validate(r[2]), r[3]) for r in rows]

    def get_document(self, run_id: str, doc_id: str) -> tuple[bytes, str, str]:
        from api.db import get_conn
        with get_conn() as c:
            row = c.execute("SELECT bytes, mime, filename FROM documents WHERE id=%s AND run_id=%s", (doc_id, run_id)).fetchone()
        if not row:
            raise RunNotFound(doc_id)
        return bytes(row[0]), row[1], row[2]
