"""Workflow definition: node allow-lists per intent, default routes, and plan validation.

Why: "the boss plans but never acts" is enforced here. The boss proposes node IDs; this
module accepts only nodes on the allow-list for the detected intent, puts them in canonical
order, forces the mandatory ones (human_review before comms for claims), and falls back to
the default route if the proposal contains anything unknown. GRAPH is the static node/edge
list the canvas draws.
"""
from __future__ import annotations

# Canonical order == execution order. human_review is conditional only for support queries.
ALLOWED: dict[str, list[str]] = {
    "claim_submission": ["doc_reader", "policy_rag", "claim_checker", "boss_synth", "human_review", "comms", "audit"],
    "support_query": ["policy_rag", "boss_synth", "human_review", "comms", "audit"],
    "document_only": ["doc_reader", "comms", "audit"],
    "complaint": ["policy_rag", "boss_synth", "human_review", "comms", "audit"],
}
MANDATORY: dict[str, set[str]] = {
    "claim_submission": {"policy_rag", "claim_checker", "boss_synth", "human_review", "comms", "audit"},
    "support_query": {"policy_rag", "boss_synth", "human_review", "comms", "audit"},   # gate skips itself when confident
    "document_only": {"doc_reader", "comms", "audit"},
    "complaint": {"boss_synth", "human_review", "comms", "audit"},
}
DEFAULT_ROUTE = ALLOWED          # the full canonical list is each intent's default route
INITIAL_PLAN = ["guard", "triage", "boss_plan"]


def validate_plan(intent: str, proposed: list[str] | None, has_docs: bool) -> tuple[list[str], list[str]]:
    """Return (plan, notes). Unknown node -> default route; otherwise canonical order + mandatory nodes."""
    notes: list[str] = []
    allowed = ALLOWED[intent]
    if not proposed or any(n not in allowed for n in proposed):
        bad = [n for n in (proposed or []) if n not in allowed]
        notes.append(f"Plan rejected (unknown/disallowed nodes {bad}); default route for {intent} used.")
        chosen = set(DEFAULT_ROUTE[intent])
    else:
        chosen = set(proposed)
        for n in MANDATORY[intent] - chosen:
            notes.append(f"Mandatory node {n} added.")
        chosen |= MANDATORY[intent]
    if not has_docs and "doc_reader" in chosen:
        chosen.discard("doc_reader")
        notes.append("doc_reader skipped: no documents.")
    if has_docs and "doc_reader" in MANDATORY[intent]:
        chosen.add("doc_reader")
    return [n for n in allowed if n in chosen], notes


# Static graph for the canvas (UI_UX §3). kind drives the node component in M4.
GRAPH = {
    "nodes": [
        {"id": "trigger", "label": "Trigger", "kind": "trigger", "model": None},
        {"id": "guard", "label": "Guard", "kind": "guard", "model": "prompt-guard-2-86m"},
        {"id": "triage", "label": "Triage", "kind": "agent", "model": "gpt-oss-20b"},
        {"id": "boss_plan", "label": "Boss · Plan", "kind": "boss", "model": "gpt-oss-120b"},
        {"id": "doc_reader", "label": "Doc Reader", "kind": "agent", "model": "qwen3.8-27b · vision"},
        {"id": "policy_rag", "label": "Policy RAG", "kind": "agent", "model": "gpt-oss-20b"},
        {"id": "claim_checker", "label": "Claim Checker", "kind": "agent", "model": "rules + qwen3.8-27b"},
        {"id": "boss_synth", "label": "Boss · Synthesise", "kind": "boss", "model": "gpt-oss-120b"},
        {"id": "human_review", "label": "Claims Officer Review", "kind": "human", "model": None},
        {"id": "comms", "label": "Comms", "kind": "output", "model": "gpt-oss-20b"},
        {"id": "audit", "label": "Audit", "kind": "output", "model": None},
    ],
    "edges": [("trigger", "guard"), ("guard", "triage"), ("triage", "boss_plan"), ("boss_plan", "doc_reader"),
              ("boss_plan", "policy_rag"), ("doc_reader", "policy_rag"), ("policy_rag", "claim_checker"),
              ("claim_checker", "boss_synth"), ("policy_rag", "boss_synth"), ("boss_synth", "human_review"),
              ("human_review", "comms"), ("comms", "audit")],
}
