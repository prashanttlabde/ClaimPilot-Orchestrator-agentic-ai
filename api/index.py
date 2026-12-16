"""FastAPI entrypoint for ClaimPilot.

Why this file exists: Vercel runs `api/index.py` as a Python function next to the
Next.js app (the Next.js + FastAPI starter pattern), so one repo and one deploy
serve both UI and API. Every route lives under /api/py so the same URLs work in
dev (Next proxies to uvicorn) and in production (vercel.json rewrite).

Routes are thin: they build a run, step it, or read it. All logic lives in api/graph.
Nothing here can change a claim's status; only POST /decision (M5) will (rule 2).
"""
from __future__ import annotations

from datetime import date
from typing import Any

import hmac
import os
import re
from typing import Literal

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from api.agents.base import Ctx
from api.graph import executor
from api.ratelimit import (Limiter, PgLimiter, enforce_run_limit, pin_throttled, record_pin_failure)
from api.tools.uploads import UploadError, validate_upload
from api.graph.decision import DecisionError, record_decision
from api.graph.scenarios import SAMPLE_DIR, SCENARIOS, build_run
from api.graph.store import PgRunStore, RunBusy, RunNotFound
from api.graph.workflow import GRAPH

app = FastAPI(docs_url="/api/py/docs", openapi_url="/api/py/openapi.json")


# Dependencies are functions so tests can swap them via app.dependency_overrides.
def get_store() -> Any:
    return PgRunStore()


def get_limiter() -> Limiter:
    return PgLimiter()


def get_ctx() -> Ctx:
    from api.llm.router import get_router
    from api.tools.sql_tools import PgCatalog, PgDocStore
    return Ctx(router=get_router(), catalog=PgCatalog(), docs=PgDocStore(), today=date.today())


class CreateRun(BaseModel):
    scenario: str
    message: str | None = Field(default=None, max_length=500)   # only honoured for scenario D (free-text question)


class DecisionBody(BaseModel):
    action: Literal["approve", "reject", "request_info"]
    note: str | None = None
    payable_amount: float | None = None
    pin: str


# Demo officer gate: a shared PIN from DEMO_OFFICER_PIN (server-side only). It is a demo guard against
# strangers on a public URL, not authentication; production would use SSO and roles. Wrong attempts are
# throttled per client (5 per 10 minutes) with the Neon-backed limiter in api/ratelimit.py.
def check_officer_pin(request: Request, pin: str, limiter: Limiter) -> None:
    load_dotenv(".env.local")
    expected = os.environ.get("DEMO_OFFICER_PIN", "")
    if not expected:
        raise HTTPException(503, "Officer PIN is not configured on the server.")
    if pin_throttled(request, limiter):
        raise HTTPException(429, "Too many wrong PIN attempts. Try again in a few minutes.")
    if not hmac.compare_digest(pin.encode(), expected.encode()):
        record_pin_failure(request, limiter)
        raise HTTPException(401, "Wrong officer PIN.")


@app.get("/api/py/health")
def health() -> dict[str, bool]:
    """Liveness probe used by the M0 acceptance check and later by uptime checks."""
    return {"ok": True}


@app.get("/api/py/scenarios")
def scenarios() -> dict[str, Any]:
    return {k: {"title": v["title"], "channel": v["channel"], "documents": v["docs"]} for k, v in SCENARIOS.items()}


@app.post("/api/py/runs")
def create_run(body: CreateRun, request: Request, store: Any = Depends(get_store),
               limiter: Limiter = Depends(get_limiter)) -> dict[str, Any]:
    enforce_run_limit(request, limiter)
    if body.scenario not in SCENARIOS:
        raise HTTPException(422, f"scenario must be one of {sorted(SCENARIOS)}")
    state, docs = build_run(body.scenario, date.today(), body.message if body.scenario == "D" else None)
    store.create(state, docs)
    return {"run_id": state.run_id, "status": "created", "plan": state.plan, "graph": GRAPH}


@app.post("/api/py/runs/{run_id}/step")
def step_run(run_id: str, store: Any = Depends(get_store), ctx: Ctx = Depends(get_ctx)) -> dict[str, Any]:
    """Execute exactly one node, persist it, return (engineering rule 1)."""
    try:
        return executor.step(store, run_id, ctx)
    except RunNotFound:
        raise HTTPException(404, "run not found")
    except RunBusy:
        raise HTTPException(409, "another request is stepping this run")


@app.get("/api/py/runs/{run_id}")
def get_run(run_id: str, store: Any = Depends(get_store)) -> dict[str, Any]:
    try:
        h = store.get(run_id)
    except RunNotFound:
        raise HTTPException(404, "run not found")
    state = h.state.model_dump(mode="json", exclude={"pii_map"})     # the token->PII map never leaves the server
    return {"run_id": h.id, "status": h.status, "intent": h.intent, "state": state, "steps": h.steps,
            "total_tokens": h.total_tokens, "total_cost_usd": h.total_cost, "is_recording": h.is_recording, "graph": GRAPH}


@app.get("/api/py/samples/{filename}")
def sample_file(filename: str) -> FileResponse:
    """Serve the synthetic sample documents (scenario-card thumbnails). The strict name pattern
    (no slashes or dots beyond the extension) makes path traversal impossible."""
    if not re.fullmatch(r"[a-z_]+\.(png|pdf)", filename) or not (SAMPLE_DIR / filename).is_file():
        raise HTTPException(404, "sample not found")
    return FileResponse(SAMPLE_DIR / filename)


@app.post("/api/py/runs/{run_id}/decision")
def decide(run_id: str, body: DecisionBody, request: Request, store: Any = Depends(get_store),
           limiter: Limiter = Depends(get_limiter)) -> dict[str, Any]:
    """The human decision. PIN first (so a stranger learns nothing about the run), then the business rules."""
    check_officer_pin(request, body.pin, limiter)
    try:
        return record_decision(store, run_id, action=body.action, note=body.note, payable_amount=body.payable_amount)
    except RunNotFound:
        raise HTTPException(404, "run not found")
    except RunBusy:
        raise HTTPException(409, "another request is updating this run")
    except DecisionError as e:
        raise HTTPException(e.status, e.message)


@app.get("/api/py/review")
def review_inbox(store: Any = Depends(get_store)) -> dict[str, Any]:
    """Runs waiting for a claims officer (UI_UX §2 /review)."""
    return {"items": store.list_awaiting()}


@app.get("/api/py/runs/{run_id}/documents/{doc_id}")
def run_document(run_id: str, doc_id: str, store: Any = Depends(get_store)) -> Response:
    """Evidence shown in the review dialog. Scoped to the run so an id from another run returns 404."""
    try:
        data, mime, filename = store.get_document(run_id, doc_id)
    except RunNotFound:
        raise HTTPException(404, "document not found")
    return Response(content=data, media_type=mime, headers={"content-disposition": f'inline; filename="{filename}"'})


@app.get("/api/py/observability")
def observability() -> dict[str, Any]:
    """Aggregates for /observability (api/stats.py). Public and read-only: no run content, only counts and timings."""
    from api.stats import collect
    return collect()


@app.get("/api/py/recordings")
def recordings() -> dict[str, Any]:
    """Recorded runs for Replay mode, plus whether live quota is healthy (the UI recommends Replay when it is not)."""
    from api.recordings import status
    return status()


@app.post("/api/py/runs/upload")
async def create_upload_run(request: Request, message: str = Form(..., min_length=1, max_length=500),
                            files: list[UploadFile] = File(...), store: Any = Depends(get_store),
                            limiter: Limiter = Depends(get_limiter)) -> dict[str, Any]:
    """A run from the visitor's own (synthetic) documents. Everything is validated before any model sees it."""
    enforce_run_limit(request, limiter)
    from api.tools.uploads import MAX_FILE_BYTES
    if len(files) > 3:
        raise HTTPException(422, "At most 3 files per run.")
    raw = [(f.filename or "file", await f.read(MAX_FILE_BYTES + 1)) for f in files]
    try:
        clean = validate_upload(raw)
    except UploadError as e:
        raise HTTPException(e.status, e.message)
    from api.graph.scenarios import build_run_from_files
    state, docs = build_run_from_files("U", "upload", message.strip(), clean, date.today())
    store.create(state, docs)
    return {"run_id": state.run_id, "status": "created", "plan": state.plan, "graph": GRAPH}
