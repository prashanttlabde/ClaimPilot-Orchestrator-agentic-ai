"""Per-client limits for the public demo: runs per hour and wrong-PIN attempts.

Why a database-backed counter: on Vercel every request can land on a fresh serverless instance,
so an in-memory counter resets constantly and limits nothing. Neon holds one fixed-window counter
per (kind, client hash, window). Clients are identified by a salted hash of the IP so no raw
address is stored. Loopback addresses (local development, the Playwright suite) are exempt; on
Vercel the client IP comes from x-forwarded-for and is never loopback.
"""
from __future__ import annotations

import hashlib
import os
import random
import time
from typing import Any, Protocol

from fastapi import HTTPException, Request

LOOPBACK = {"127.0.0.1", "::1", "localhost"}


class Limiter(Protocol):
    def count(self, kind: str, key: str, window_s: int) -> int: ...
    def add(self, kind: str, key: str, window_s: int) -> int: ...


def _window(window_s: int) -> int:
    return int(time.time() // window_s) * window_s


class MemoryLimiter:
    def __init__(self) -> None:
        self.rows: dict[tuple[str, str, int], int] = {}

    def count(self, kind: str, key: str, window_s: int) -> int:
        return self.rows.get((kind, key, _window(window_s)), 0)

    def add(self, kind: str, key: str, window_s: int) -> int:
        k = (kind, key, _window(window_s))
        self.rows[k] = self.rows.get(k, 0) + 1
        return self.rows[k]


class PgLimiter:
    def count(self, kind: str, key: str, window_s: int) -> int:
        from api.db import get_conn
        with get_conn() as c:
            row = c.execute("SELECT count FROM rate_limits WHERE kind=%s AND ip_hash=%s AND window_start=to_timestamp(%s)",
                            (kind, key, _window(window_s))).fetchone()
        return row[0] if row else 0

    def add(self, kind: str, key: str, window_s: int) -> int:
        from api.db import get_conn
        with get_conn() as c:
            n = c.execute("INSERT INTO rate_limits (kind, ip_hash, window_start, count) VALUES (%s,%s,to_timestamp(%s),1) "
                          "ON CONFLICT (kind, ip_hash, window_start) DO UPDATE SET count = rate_limits.count + 1 RETURNING count",
                          (kind, key, _window(window_s))).fetchone()[0]
            if random.random() < 0.02:                         # tidy old windows now and then
                c.execute("DELETE FROM rate_limits WHERE window_start < now() - interval '2 days'")
        return n


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    return fwd.split(",")[0].strip() or (request.client.host if request.client else "unknown")


def client_key(request: Request) -> str:
    salt = os.environ.get("RATE_LIMIT_SALT", "claimpilot-demo")
    return hashlib.sha256(f"{salt}:{client_ip(request)}".encode()).hexdigest()[:16]


def enforce_run_limit(request: Request, limiter: Limiter) -> None:
    """10 runs per client per hour (ARCHITECTURE §7). Tell the visitor about Replay mode, which costs no quota."""
    if client_ip(request) in LOOPBACK:
        return
    limit, window = int(os.environ.get("RUNS_PER_HOUR", "10")), 3600
    if limiter.add("runs", client_key(request), window) > limit:
        retry = window - int(time.time() % window)
        raise HTTPException(429, f"Run limit reached ({limit} per hour for the public demo). Try again in {retry // 60 + 1} min, "
                                 "or switch on Replay mode on the home page, which uses no quota.",
                            headers={"Retry-After": str(retry)})


def pin_throttled(request: Request, limiter: Limiter, max_fails: int = 5, window_s: int = 600) -> bool:
    return client_ip(request) not in LOOPBACK and limiter.count("pin", client_key(request), window_s) >= max_fails


def record_pin_failure(request: Request, limiter: Limiter, window_s: int = 600) -> None:
    if client_ip(request) not in LOOPBACK:
        limiter.add("pin", client_key(request), window_s)
