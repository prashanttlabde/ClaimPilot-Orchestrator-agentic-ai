"""The `search_policy_clauses` tool: its Groq tool-calling JSON schema and its executor.

Why separate: the schema is what the model sees, the executor is what we trust. We never
execute anything the model asks for except this one read-only search, and we clamp its
arguments (k, product) ourselves.
"""
from __future__ import annotations

import json
from typing import Any

SEARCH_TOOL = {
    "type": "function",
    "function": {
        "name": "search_policy_clauses",
        "description": "Full-text search over the policy wording. Returns the best matching clauses with their numbers.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Short keywords, e.g. 'cataract waiting period'."},
                "product": {"type": "string", "enum": ["Health Indemnity", "Private Car Package", "Travel"]},
                "k": {"type": "integer", "minimum": 1, "maximum": 5},
            },
            "required": ["query"],
        },
    },
}


def parse_tool_call(call: Any) -> dict:
    """Extract and sanitise arguments from a Groq tool_call object; ignore anything unexpected."""
    try:
        args = json.loads(call.function.arguments or "{}")
    except (json.JSONDecodeError, AttributeError):
        return {}
    return args if isinstance(args, dict) else {}


def clamp_k(v: Any) -> int:
    try:
        return max(1, min(int(v), 5))
    except (TypeError, ValueError):
        return 5
