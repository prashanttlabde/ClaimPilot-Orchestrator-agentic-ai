"""The graph executor: hand-written, one node per call (engineering rule 1).

Why not LangGraph: the whole engine is `step()` below. It loads the run under a row lock,
runs exactly ONE node from the plan, persists a run_steps row, updates the state machine
(created -> running -> awaiting_human -> running -> completed | quarantined | failed) and returns.
No threads, no long requests: the browser calls it in a loop, a refresh resumes where it was,
and the canvas animation is honest because each node really is one HTTP request.

Special cases, all explicit here:
  * boss_plan: the proposed plan is validated against the allow-list before it is installed.
  * human_review: blocks (awaiting_human) until state.decision exists; skipped for confident
    support answers (requires_human == False).
  * guard unsafe / OCR unsafe: status quarantined, graph stops, nothing downstream runs.
  * router exhausted or schema invalid twice: node = needs_human; remaining automated nodes are
    dropped and the run jumps to the human review.
"""
from __future__ import annotations

import time
from dataclasses import asdict
from typing import Any, Callable

from api.agents import audit, boss, claim_checker, comms, doc_reader, guard, policy_rag, triage
from api.agents.base import Ctx, NodeResult
from api.graph.state import RunState
from api.graph.workflow import validate_plan
from api.llm.router import CallFailed, QuotaExhausted, RouterError, ValidationFailed

NODES: dict[str, Callable[[RunState, Ctx], NodeResult]] = {
    "guard": guard.run, "triage": triage.run, "boss_plan": boss.plan, "doc_reader": doc_reader.run,
    "policy_rag": policy_rag.run, "claim_checker": claim_checker.run, "boss_synth": boss.synthesise,
    "comms": comms.run, "audit": audit.run,
}
TERMINAL = {"completed", "failed", "quarantined"}
RECOVERABLE = (QuotaExhausted, ValidationFailed, CallFailed)
AFTER_FAILURE = ("human_review", "comms", "audit")     # what still runs once a node needs a human


def _result(run: Any, node: str | None, node_status: str, summary: str = "", **extra: Any) -> dict[str, Any]:
    s = run.state
    return {"run_id": run.id, "status": run.status, "node": node, "node_status": node_status, "summary": summary,
            "cursor": s.cursor, "plan": s.plan, **extra}


def _advance(run: Any) -> None:
    run.state.cursor += 1
    run.state.steps_done += 1
    run.status = "completed" if run.state.cursor >= len(run.state.plan) else "running"


def _log_lines(res: NodeResult, extra: list[Any] | None = None) -> dict[str, Any]:
    attempts = [asdict(a) for r in res.router for a in r.attempts] + [asdict(a) for a in (extra or [])]
    interesting = [a for a in attempts if a["outcome"] != "ok"]
    by_model: dict[str, dict[str, int]] = {}        # real per-model usage, for the canvas token meters
    for r in res.router:
        m = by_model.setdefault(r.model_used, {"tokens": 0, "calls": 0})
        m["tokens"] += r.prompt_tokens + r.completion_tokens
        m["calls"] += sum(1 for a in r.attempts if a.outcome == "ok")
    return {"lines": res.logs, "attempts": attempts, "retries_or_skips": len(interesting), "by_model": by_model}


def _human_gate(run: Any, node: str) -> dict[str, Any]:
    s = run.state
    if s.requires_human is False:                                     # confident support answer
        run.add_step({"node_id": node, "agent": node, "status": "skipped", "summary": "not needed: confident answer",
                      "input": None, "output": None})
        _advance(run)
        return _result(run, node, "skipped", "human review not needed")
    if s.decision is None:
        if run.status != "awaiting_human":                            # record the pause once
            run.add_step({"node_id": node, "agent": node, "status": "blocked",
                          "summary": "Waiting for claims officer", "input": None, "output": None})
        run.status = "awaiting_human"
        return _result(run, node, "blocked", "Waiting for claims officer")
    run.add_step({"node_id": node, "agent": node, "status": "done", "input": None,
                  "output": s.decision.model_dump(), "summary": f"officer decided: {s.decision.action}"})
    _advance(run)
    return _result(run, node, "done", f"officer decided: {s.decision.action}")


def step(store: Any, run_id: str, ctx: Ctx, nodes: dict[str, Callable] | None = None) -> dict[str, Any]:
    nodes = nodes or NODES
    with store.locked(run_id) as run:
        s = run.state
        if run.status in TERMINAL:
            return _result(run, None, "idle", "run already finished")
        if s.cursor >= len(s.plan):
            run.status = "completed"
            return _result(run, None, "idle", "no more nodes")
        node = s.plan[s.cursor]
        if node == "human_review":
            return _human_gate(run, node)

        t0, extra_attempts = time.monotonic(), []
        try:
            res = nodes[node](s, ctx)
        except RECOVERABLE as e:                                      # rule 4: mark needs_human, keep the raw error
            extra_attempts = e.attempts
            res = NodeResult(output={"error": str(e)}, status="needs_human", error=str(e),
                             logs=[f"{type(e).__name__}: {e}"], summary=f"needs human: {e}"[:200])
        except Exception as e:                                        # a bug, not a model problem: fail loudly
            run.add_step({"node_id": node, "agent": node, "status": "failed", "error": repr(e),
                          "summary": f"failed: {e}"[:200], "input": None, "output": None})
            run.status = "failed"
            return _result(run, node, "failed", repr(e))
        latency = int((time.monotonic() - t0) * 1000)

        if node == "boss_plan" and res.status == "done":
            plan, notes = validate_plan(s.triage.intent, s.proposed_plan, bool(s.documents))
            s.plan = s.plan[:s.cursor + 1] + plan
            run.intent = s.triage.intent
            res.logs += notes + [f"installed plan: {plan}"]
            res.summary = f"planned {len(plan)} nodes" + (" (corrected)" if notes else "")
        if res.status == "needs_human":
            tail = [n for n in s.plan[s.cursor + 1:] if n in AFTER_FAILURE]
            if node != "comms" and "human_review" not in tail:
                tail = ["human_review"] + tail
            s.plan = s.plan[:s.cursor + 1] + tail
            s.flags.append(f"{node}: needs human ({res.error or 'see logs'})")

        p = sum(r.prompt_tokens for r in res.router)
        c = sum(r.completion_tokens for r in res.router)
        cost = sum(r.cost_usd for r in res.router)
        last = res.router[-1] if res.router else None
        primary = res.router[0] if res.router else None      # the node's main model (not a trailing guard scan)
        run.add_step({"node_id": node, "agent": node, "model": primary.model_used if primary else None,
                      "prompt_version": res.prompt_version, "status": res.status, "input": res.input,
                      "output": res.output, "prompt_tokens": p, "completion_tokens": c, "latency_ms": latency,
                      "cost_usd": cost, "fallback_used": any(r.fallback_used for r in res.router),
                      "error": res.error, "summary": res.summary, "logs": _log_lines(res, extra_attempts),
                      "headroom": asdict(last.headroom) if last else None})
        s.tokens_total += p + c
        s.cost_total += cost
        run.total_tokens, run.total_cost = s.tokens_total, s.cost_total

        if res.status == "quarantined":
            s.cursor += 1
            s.steps_done += 1
            run.status = "quarantined"
        else:
            _advance(run)
        return _result(run, node, res.status, res.summary, tokens=p + c, latency_ms=latency,
                       model=primary.model_used if primary else None,
                       fallback_used=any(r.fallback_used for r in res.router), output=res.output)
