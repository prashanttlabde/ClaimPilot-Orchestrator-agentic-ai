"""Lazy Groq SDK client.

Why max_retries=0: retry policy belongs to ModelRouter (it must know about
fallbacks and quotas), so the SDK must not silently retry behind its back.
"""
from __future__ import annotations

import os

from dotenv import load_dotenv
from groq import Groq

_client: Groq | None = None


def get_client() -> Groq:
    global _client
    if _client is None:
        load_dotenv(".env.local")
        key = os.environ.get("GROQ_API_KEY")
        if not key:
            raise RuntimeError("GROQ_API_KEY is not set.")
        _client = Groq(api_key=key, max_retries=0, timeout=30.0)
    return _client
