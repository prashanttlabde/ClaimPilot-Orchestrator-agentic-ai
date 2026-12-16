"""Executor behaviour with stub nodes: plan validation, the human gate, quarantine, needs_human."""
from datetime import date

import pytest

from api.agents.base import (Ctx, HumanDecision, NodeResult, Recommendation, TriageResult)
from api.graph import executor
from api.graph.state import RunState
from api.graph.store import MemoryRunStore, RunNotFound
from api.graph.workflow import INITIAL_PLAN, validate_plan
from api.llm.router import QuotaExhausted

CTX = Ctx(router=None, catalog=None, docs=None, today=date.today())  # type: ignore[arg-type]


def make_run(plan=None, docs=0):
    store = MemoryRunStore()
    st = RunState(run_id="r1", scenario="A", created_on=date.today(), plan=plan or list(INITIAL_PLAN))
    store.create(st, {})
    return store


def stub(summary="ok", status="done", mutate=None):
    def node(state, ctx):
        if mutate:
            mutate(state)
        return NodeResult(output={"n": summary}, summary=summary, status=status)
    return node


def triage_stub(intent="claim_submission"):
    def mutate(s):
        s.triage = TriageResult(intent=intent, line_of_business="health", urgency="low", summary="x", confidence=0.9)
    return stub("triage", mutate=mutate)


def test_validate_plan_rejects_unknown_node_and_uses_default_route():
    plan, notes = validate_plan("claim_submission", ["doc_reader", "delete_database"], True)
    assert plan == ["doc_reader", "policy_rag", "claim_checker", "boss_synth", "human_review", "comms", "audit"]
    assert "rejected" in notes[0]


def test_validate_plan_forces_mandatory_nodes_and_canonical_order():
    plan, notes = validate_plan("claim_submission", ["comms", "doc_reader", "claim_checker"], True)
    assert plan.index("human_review") < plan.index("comms") and "boss_synth" in plan
    assert any("human_review" in n for n in notes)


def test_validate_plan_skips_doc_reader_without_documents():
    plan, _ = validate_plan("claim_submission", None, False)
    assert "doc_reader" not in plan


def test_support_plan_never_requires_doc_reader_and_always_keeps_the_human_gate():
    """The gate node skips itself for confident answers, but must be in the plan so low confidence can escalate."""
    plan, notes = validate_plan("support_query", ["policy_rag", "boss_synth", "comms", "audit"], False)
    assert "doc_reader" not in plan and "human_review" in plan and "Mandatory node human_review added." in notes


def test_step_runs_exactly_one_node_and_boss_plan_installs_validated_plan():
    store = make_run()
    nodes = {"guard": stub("guard"), "triage": triage_stub(),
             "boss_plan": stub("plan", mutate=lambda s: setattr(s, "proposed_plan", ["policy_rag", "rm -rf"]))}
    r1 = executor.step(store, "r1", CTX, nodes)
    assert (r1["node"], r1["cursor"], r1["status"]) == ("guard", 1, "running")
    executor.step(store, "r1", CTX, nodes)
    r3 = executor.step(store, "r1", CTX, nodes)
    assert r3["node"] == "boss_plan" and "rm -rf" not in r3["plan"] and "human_review" in r3["plan"]
    assert len(store.get("r1").steps) == 3
    assert store.get("r1").steps[2]["summary"].startswith("planned ") and "corrected" in store.get("r1").steps[2]["summary"]


def test_human_gate_blocks_until_decision_then_continues():
    store = make_run(plan=["human_review", "audit"])
    nodes = {"audit": stub("audit")}
    a = executor.step(store, "r1", CTX, nodes)
    b = executor.step(store, "r1", CTX, nodes)
    assert a["node_status"] == "blocked" and b["status"] == "awaiting_human"
    assert [s["status"] for s in store.get("r1").steps] == ["blocked"]       # pause recorded once
    store.get("r1").state.decision = HumanDecision(action="approve")
    c = executor.step(store, "r1", CTX, nodes)
    d = executor.step(store, "r1", CTX, nodes)
    assert c["node_status"] == "done" and d["status"] == "completed"


def test_human_review_skipped_when_support_answer_is_confident():
    store = make_run(plan=["human_review", "audit"])
    store.get("r1").state.requires_human = False
    r = executor.step(store, "r1", CTX, {"audit": stub()})
    assert r["node_status"] == "skipped" and r["status"] == "running"


def test_quarantine_stops_the_graph():
    store = make_run(plan=["guard", "triage"])
    nodes = {"guard": stub("unsafe", status="quarantined"), "triage": stub()}
    r = executor.step(store, "r1", CTX, nodes)
    assert r["status"] == "quarantined"
    again = executor.step(store, "r1", CTX, nodes)
    assert again["node_status"] == "idle" and len(store.get("r1").steps) == 1


def test_quota_exhausted_marks_needs_human_and_jumps_to_review():
    store = make_run(plan=["doc_reader", "policy_rag", "claim_checker", "boss_synth", "human_review", "comms", "audit"])

    def boom(state, ctx):
        raise QuotaExhausted("no vision model", [])
    r = executor.step(store, "r1", CTX, {"doc_reader": boom})
    h = store.get("r1")
    assert r["node_status"] == "needs_human" and h.state.plan == ["doc_reader", "human_review", "comms", "audit"]
    assert h.steps[0]["error"] == "no vision model" and h.state.flags


def test_unexpected_exception_fails_the_run_with_error_recorded():
    store = make_run(plan=["guard"])

    def bug(state, ctx):
        raise ZeroDivisionError("bug")
    r = executor.step(store, "r1", CTX, {"guard": bug})
    assert r["status"] == "failed" and "ZeroDivisionError" in store.get("r1").steps[0]["error"]


def test_unknown_run_raises():
    with pytest.raises(RunNotFound):
        executor.step(MemoryRunStore(), "nope", CTX)
