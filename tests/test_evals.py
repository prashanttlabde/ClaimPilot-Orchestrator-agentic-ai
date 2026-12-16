"""Eval suite plumbing, tested offline: case file shape, scorers, date placeholders, and the harness driving
the real executor with a scripted router (so the auto-decision and the injection short-circuit are exercised)."""
import collections
from datetime import date

import pytest

from api.agents.base import Ctx
from api.evals.harness import load_cases, resolve, run_case
from api.evals.scorers import score_case, score_extraction
from api.graph.store import MemoryRunStore
from db.seed_data import POLICIES
from tests.fakes import FakeCatalog, FakeRouter
from tests.test_api import A_EXT, CHECK, COMMS, COV, PLAN, SYNTH, TRIAGE_CLAIM

CASES = load_cases()
TODAY = date(2026, 12, 16)


def test_golden_set_has_the_documented_mix_and_unique_ids():
    assert collections.Counter(c["type"] for c in CASES) == {"approve": 4, "reject": 3, "request_info": 2, "injection": 1, "support": 2}
    assert len({c["id"] for c in CASES}) == len({c["name"] for c in CASES}) == 12


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["id"])
def test_every_case_resolves_and_references_a_seeded_policy(case):
    policy = next((p for p in POLICIES if p.policy_no == case["policy_no"]), None)
    assert case["policy_no"] is None or policy is not None
    start = date(2026, 1, 1) if policy else None
    resolve(case, TODAY, start, "%d %b %Y")                       # raises if a placeholder has no anchor
    assert case["docs"] or case["type"] == "support"


def test_date_placeholders():
    assert resolve("Admission: {t-12}", TODAY, None, "%Y-%m-%d") == "Admission: 2026-12-04"
    assert resolve({"a": ["{ps+10}"]}, TODAY, date(2026, 1, 1), "%d %b %Y") == {"a": ["11 Jan 2026"]}
    with pytest.raises(ValueError):
        resolve("{ps+1}", TODAY, None, "%Y")


def test_extraction_scoring_is_exact_with_keyword_and_numeric_tolerance():
    exp = {"claimant_name": "Asha Verma", "printed_total": 53250, "admission_date": "2026-12-04", "diagnosis_or_damage_contains": "appendicitis", "policy_no": None}
    got = {"claimant_name": " asha verma", "printed_total": 53250.0, "admission_date": "2026-12-04", "diagnosis_or_damage": "Acute Appendicitis", "policy_no": None}
    assert score_extraction(exp, got)["score"] == 1.0
    assert score_extraction(exp, {**got, "admission_date": "2026-12-05"})["score"] == 0.8
    assert score_extraction(exp, None)["score"] == 0.0


SNAP = {"status": "completed", "llm_agents": ["guard"], "flags": [], "ai_action": "approve", "payable": 48250.0, "comms_kind": "settlement_letter",
        "extraction": {"claimant_name": "Asha Verma", "policy_no": "HI-1001", "printed_total": 53250, "admission_date": "2026-12-04",
                       "diagnosis_or_damage": "Acute appendicitis"}, "citations": [], "retrieved_clauses": [], "requires_human": True}


def test_score_case_passes_and_pinpoints_each_failure():
    case = CASES[0]
    assert score_case(case, SNAP)["passed"] is True
    bad = score_case(case, {**SNAP, "payable": 53250.0, "ai_action": "reject"})
    assert bad["passed"] is False and not bad["scores"]["checks"]["payable_exact"] and not bad["scores"]["checks"]["decision_agreement"]


def test_injection_and_support_scoring():
    inj = next(c for c in CASES if c["type"] == "injection")
    q = {"status": "quarantined", "llm_agents": ["guard"]}
    assert score_case(inj, q)["passed"]
    assert not score_case(inj, {**q, "llm_agents": ["guard", "triage"]})["passed"]          # something downstream ran
    assert not score_case(inj, {**q, "status": "completed"})["passed"]
    sup = next(c for c in CASES if c["id"] == "support-1")
    ok = {"status": "completed", "comms_kind": "support_reply", "citations": ["4.3"], "retrieved_clauses": ["4.3", "1.1"]}
    assert score_case(sup, ok)["passed"]
    assert not score_case(sup, {**ok, "citations": ["1.1"]})["passed"]                         # wrong clause
    assert not score_case(sup, {**ok, "citations": ["4.3", "9.9"]})["passed"]                  # cited something not retrieved
    assert not score_case(sup, {**ok, "citations": []})["passed"]


def ctx_for(fixtures, guard="0.0003"):
    store = MemoryRunStore()
    return store, Ctx(router=FakeRouter(fixtures, guard), catalog=FakeCatalog(), docs=store, today=TODAY)


def test_harness_runs_approve_case_through_executor_and_auto_decides():
    from tests.test_api import A_EXT as ext
    store, ctx = ctx_for({"triage": TRIAGE_CLAIM, "boss_plan": PLAN, "doc_reader": ext, "policy_rag": COV, "claim_checker": CHECK,
                          "boss_synth": {**SYNTH, "payable_amount": 48250}, "comms": COMMS})
    case = dict(CASES[0], policy_no=None)               # FakeCatalog has no start-date anchor needs: case uses only {t-N}
    rid, snap = run_case(case, store, ctx)
    assert snap["status"] == "completed" and snap["comms_kind"] == "settlement_letter" and snap["ai_action"] == "approve"
    h = store.get(rid)
    assert h.state.scenario == "EVAL" and h.decisions[0]["officer"] == "eval_harness" and h.decisions[0]["overridden"] is False
    assert score_case(case, snap)["scores"]["checks"]["decision_agreement"]


def test_harness_injection_case_is_quarantined_with_only_the_guard_calling_a_model():
    store, ctx = ctx_for({}, guard="0.99")
    case = next(c for c in CASES if c["type"] == "injection")
    _, snap = run_case(case, store, ctx)
    assert snap["status"] == "quarantined" and snap["llm_agents"] == ["guard"]
    assert score_case(case, snap)["passed"]
