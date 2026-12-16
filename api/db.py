"""Database access: one lazily-created psycopg v3 pool.

Why lazy + tiny: on Vercel every cold start is a new process, so we must not
connect at import time (it slows cold starts and breaks tests without a DB).
max_size=3 keeps us far below Neon's connection limits even with many
concurrent function instances; Neon's pooler (pgbouncer, transaction mode)
does the real multiplexing, which is why DATABASE_URL must be the `-pooler` host.
"""
from __future__ import annotations

import atexit
import os
from contextlib import contextmanager
from typing import Iterator

import psycopg
from dotenv import load_dotenv
from psycopg_pool import ConnectionPool

_pool: ConnectionPool | None = None


def database_url() -> str:
    load_dotenv(".env.local")  # no-op on Vercel, where env vars are injected
    url = os.environ.get("DATABASE_URL", "")
    if not url:
        raise RuntimeError("DATABASE_URL is not set (use the Neon *pooled* string).")
    return url


def get_pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        _pool = ConnectionPool(
            database_url(),
            min_size=0,
            max_size=3,
            # pgbouncer in transaction mode cannot keep server-side prepared statements.
            # autocommit: every single statement costs ONE network round trip instead of three
            # (BEGIN, statement, COMMIT); multi-statement work opts in with `conn.transaction()`.
            kwargs={"prepare_threshold": None, "autocommit": True},
            open=True,
        )
    return _pool


def close_pool() -> None:
    """Close the pool so worker threads stop cleanly (scripts, tests, shutdown)."""
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


atexit.register(close_pool)


@contextmanager
def get_conn() -> Iterator[psycopg.Connection]:
    """Borrow an autocommit connection. Wrap multi-statement work in `with conn.transaction():`."""
    with get_pool().connection() as conn:
        yield conn
