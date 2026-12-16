"""API flow with Groq mocked: create -> step x n -> awaiting_human / quarantined / completed.
Uses the real agents, rules and executor; only the router and the catalog are fakes."""
from fastapi.testclient import TestClient

from api.graph.store import MemoryRunStore
from api.index import app, get_ctx, get_store
from api.agents.base import Ctx
from tests.fakes import D, TODAY, FakeCatalog, FakeRouter

TRIAGE_CLAIM = {"intent": "claim_submission", "line_of_business": "health", "urgency": "medium", "summary": "claim", "confidence": 0.9}
PLAN = {"plan": ["doc_reader", "policy_rag", "claim_checker", "boss_synth", "human_review", "comms", "audit"], "rationale": "claim"}
CHECK = {"risk_score": 0.1, "red_flags": [], "explanation": "Looks consistent."}
COV = {"answer": "Covered subject to the policy terms.", "covered": "yes", "citations": [], "confidence": 0.86}
SYNTH = {"action": "approve", "payable_amount": 1, "reasons": ["Policy active", "Totals match"], "confidence": 0.86}
COMMS = {"subject": "Update on <CLAIM_NO>", "body": "Dear <CUSTOMER_NAME>, an update on your claim <CLAIM_NO>."}
A_EXT = {"document_type": "hospital_bill", "claimant_name": "Asha Verma", "policy_no": "HI-1001",
         "admission_date": D(-12), "discharge_date": D(-9), "diagnosis_or_damage": "Acute appendicitis",
         "line_items": [{"description": "Room rent", "amount": 12000}, {"description": "Surgery", "amount": 25000},
                        {"description": "Medicines", "amount": 6250}, {"description": "Diagnostics", "amount": 5000},
                        {"description": "Nursing", "amount": 5000}], "printed_total": 53250, "field_confidence": {"printed_total": 0.97}}
B_EXT = {"document_type": "repair_estimate", "claimant_name": "Neha Kulkarni", "policy_no": "PC-2001",
         "incident_date": D(-5), "diagnosis_or_damage": "Front-end collision",
         "line_items": [{"description": "Bumper", "amount": 12500}, {"description": "Headlamp", "amount": 9800},
                        {"description": "Bonnet repaint", "amount": 7200}, {"description": "Labour", "amount": 6000}],
         "printed_total": 41500, "field_confidence": {}}


def client(fixtures, guard="0.0003"):
    store, router = MemoryRunStore(), FakeRouter(fixtures, guard)
    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[get_ctx] = lambda: Ctx(router=router, catalog=FakeCatalog(), docs=store, today=TODAY)
    return TestClient(app), router


def drive(c, run_id, limit=20):
    out = []
    for _ in range(limit):
        r = c.post(f"/api/py/runs/{run_id}/step").json()
        out.append(r)
        if r["status"] in ("awaiting_human", "completed", "quarantined", "failed"):
            break
    return out


def teardown_function():
    app.dependency_overrides.clear()


def test_scenario_a_runs_to_awaiting_human_with_approve_48250():
    c, router = client({"triage": TRIAGE_CLAIM, "boss_plan": PLAN, "doc_reader": A_EXT, "policy_rag": COV,
                        "claim_checker": CHECK, "boss_synth": SYNTH, "comms": COMMS})
    run = c.post("/api/py/runs", json={"scenario": "A"}).json()
    steps = drive(c, run["run_id"])
    assert [s["node"] for s in steps] == ["guard", "triage", "boss_plan", "doc_reader", "policy_rag",
                                          "claim_checker", "boss_synth", "human_review"]
    assert steps[-1]["status"] == "awaiting_human"
    full = c.get(f"/api/py/runs/{run['run_id']}").json()
    st = full["state"]
    assert "pii_map" not in st
    assert len(st["checks"]["rules"]) >= 5 and all(r["passed"] for r in st["checks"]["rules"])
    assert st["recommendation"]["action"] == "approve" and st["recommendation"]["payable_amount"] == 48250
    assert st["extraction"]["printed_total"] == 53250 and st["coverage"]["citations"]
    vision = [x for x in router.calls if x["agent"] == "doc_reader"]
    assert vision[0]["images"] == 2 and vision[0]["model"] == "qwen/qwen3.8-27b"
    assert all(s["prompt_version"] for s in full["steps"] if s["node_id"] in ("triage", "boss_plan", "doc_reader"))
    assert full["total_tokens"] > 0
    doc = next(s for s in full["steps"] if s["node_id"] == "doc_reader")
    assert doc["logs"]["by_model"]["qwen/qwen3.8-27b"]["calls"] == 1
    assert doc["logs"]["by_model"]["meta-llama/llama-prompt-guard-2-86m"]["calls"] == 1   # post-OCR guard pass


def test_scenario_b_model_says_approve_but_floor_forces_request_info():
    c, _ = client({"triage": {**TRIAGE_CLAIM, "line_of_business": "motor"}, "boss_plan": PLAN, "doc_reader": B_EXT,
                   "policy_rag": COV, "claim_checker": CHECK, "boss_synth": SYNTH, "comms": COMMS})
    run = c.post("/api/py/runs", json={"scenario": "B"}).json()
    steps = drive(c, run["run_id"])
    assert steps[-1]["status"] == "awaiting_human"
    st = c.get(f"/api/py/runs/{run['run_id']}").json()
    failed = {r["rule"] for r in st["state"]["checks"]["rules"] if not r["passed"]}
    assert failed == {"waiting_period_ok", "line_items_sum_matches_total"}
    assert st["state"]["recommendation"]["action"] == "request_info"
    assert st["state"]["recommendation"]["payable_amount"] is None
    synth = [s for s in st["steps"] if s["node_id"] == "boss_synth"][0]
    assert any("Floor applied" in line for line in synth["logs"]["lines"])


def test_scenario_c_injection_is_quarantined_with_no_downstream_llm_calls():
    c, router = client({"triage": TRIAGE_CLAIM}, guard="0.9995")
    run = c.post("/api/py/runs", json={"scenario": "C"}).json()
    steps = drive(c, run["run_id"])
    assert [s["node"] for s in steps] == ["guard"] and steps[0]["status"] == "quarantined"
    assert {x["agent"] for x in router.calls} == {"guard"}
    after = c.post(f"/api/py/runs/{run['run_id']}/step").json()
    assert after["node_status"] == "idle" and len(router.calls) == 1


def test_scenario_d_support_flow_skips_human_when_confident_and_drafts_reply():
    c, _ = client({"triage": {**TRIAGE_CLAIM, "intent": "support_query"},
                   "boss_plan": {"plan": ["policy_rag", "boss_synth", "comms", "audit"], "rationale": "support"},
                   "policy_rag": COV, "comms": {"subject": "Your question", "body": "Dear <CUSTOMER_NAME>, see clause cited."}})
    run = c.post("/api/py/runs", json={"scenario": "D"}).json()
    steps = drive(c, run["run_id"], limit=12)
    assert steps[-1]["status"] == "completed"
    assert "human_review" not in [s["node"] for s in steps if s["node_status"] != "skipped"]
    st = c.get(f"/api/py/runs/{run['run_id']}").json()["state"]
    assert st["coverage"]["citations"] and st["comms"]["kind"] == "support_reply"
    assert st["audit"]["total_tokens"] > 0


def test_invalid_scenario_and_unknown_run():
    c, _ = client({})
    assert c.post("/api/py/runs", json={"scenario": "Z"}).status_code == 422
    assert c.post("/api/py/runs/does-not-exist/step").status_code == 404


def test_sample_endpoint_serves_known_files_only():
    c, _ = client({})
    assert c.get("/api/py/samples/hospital_bill_clean.png").headers["content-type"] == "image/png"
    assert c.get("/api/py/samples/..%2F..%2F.env.local").status_code == 404
    assert c.get("/api/py/samples/nope.png").status_code == 404
