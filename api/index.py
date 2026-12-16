"""FastAPI entrypoint for ClaimPilot.

Why this file exists: Vercel runs `api/index.py` as a Python function next to the
Next.js app (the Next.js + FastAPI starter pattern), so one repo and one deploy
serve both UI and API. Every route lives under /api/py so the same URLs work in
dev (Next proxies to uvicorn) and in production (vercel.json rewrite).
"""
from fastapi import FastAPI

app = FastAPI(docs_url="/api/py/docs", openapi_url="/api/py/openapi.json")


@app.get("/api/py/health")
def health() -> dict[str, bool]:
    """Liveness probe used by the M0 acceptance check and later by uptime checks."""
    return {"ok": True}
