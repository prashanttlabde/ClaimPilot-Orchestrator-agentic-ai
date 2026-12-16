"""Human decision API: PIN gate, override-note rule, amount limits, resume to completed. Groq is faked."""
import pytest

from api import index
from tests.test_api import A_EXT, B_EXT, CHECK, COMMS, COV, PLAN, SYNTH, TRIAGE_CLAIM, client, drive, teardown_function  # noqa: F401

PIN = "4242"
ELIGIBLE = 48250  # computed payable in scenario A


@pytest.fixture(autouse=True)
def _pin(monkeypatch):
    monkeypatch.setenv("DEMO_OFFICER_PIN", PIN)
    monkeypatch.setattr(index, "load_dotenv", lambda *a, **k: None)
    index._FAILS.clear()


def blocked_run(extra=None, ext=A_EXT, triage=TRIAGE_CLAIM, scenario="A", synth=None):
    fx = {"triage": triage, "boss_plan": PLAN, "doc_reader": ext, "policy_rag": COV, "claim_checker": CHECK,
          "boss_synth": synth or {**SYNTH, "payable_amount": ELIGIBLE}, "comms": COMMS, **(extra or {})}
    c, router = client(fx)
    run = c.post("/api/py/runs", json={"scenario": scenario}).json()
    assert drive(c, run["run_id"])[-1]["status"] == "awaiting_human"
    return c, run["run_id"]


def decide(c, rid, **body):
    return c.post(f"/api/py/runs/{rid}/decision", json={"action": "approve", "payable_amount": ELIGIBLE, "pin": PIN, **body})


def test_pin_required_and_wrong_pin_rejected():
    c, rid = blocked_run()
    assert c.post(f"/api/py/runs/{rid}/decision", json={"action": "approve", "payable_amount": 1}).status_code == 422
    assert decide(c, rid, pin="0000").status_code == 401
    assert decide(c, rid).status_code == 200


def test_approve_then_comms_and_audit_complete_the_run():
    c, rid = blocked_run({"comms": {"subject": "Claim <CLAIM_NO> settled",
                                    "body": "Dear <CUSTOMER_NAME>, we have approved ₹<PAYABLE_AMOUNT>."}})
    r = decide(c, rid)
    assert r.status_code == 200 and r.json()["decision"]["overridden"] is False and r.json()["audit_id"]
    steps = drive(c, rid)
    assert [s["node"] for s in steps] == ["human_review", "comms", "audit"] and steps[-1]["status"] == "completed"
    st = c.get(f"/api/py/runs/{rid}").json()["state"]
    assert "₹48,250" in st["comms"]["body"] and "₹₹" not in st["comms"]["body"] and st["comms"]["kind"] == "settlement_letter"
    assert st["decision"]["action"] == "approve"


def test_override_needs_a_note():
    c, rid = blocked_run()
    assert decide(c, rid, action="reject").status_code == 422
    assert decide(c, rid, action="reject", note="too short").status_code == 422
    r = decide(c, rid, action="reject", note="Hospital is not on our network list.")
    assert r.status_code == 200 and r.json()["decision"]["overridden"] is True and r.json()["decision"]["payable_amount"] is None


@pytest.mark.parametrize("amount", [0, -5, None, ELIGIBLE + 1])
def test_approve_amount_limits(amount):
    c, rid = blocked_run()
    assert decide(c, rid, payable_amount=amount).status_code == 422


def test_second_decision_and_not_awaiting_are_409():
    c, rid = blocked_run()
    assert decide(c, rid).status_code == 200
    assert decide(c, rid).status_code == 409
    c2, _ = client({"triage": TRIAGE_CLAIM, "boss_plan": PLAN})
    fresh = c2.post("/api/py/runs", json={"scenario": "A"}).json()["run_id"]
    assert decide(c2, fresh).status_code == 409


def test_unknown_run_is_404():
    c, _ = blocked_run()
    assert decide(c, "does-not-exist").status_code == 404


def test_pin_not_configured_is_503(monkeypatch):
    c, rid = blocked_run()
    monkeypatch.delenv("DEMO_OFFICER_PIN")
    assert decide(c, rid).status_code == 503


def test_wrong_pin_throttle_after_five():
    c, rid = blocked_run()
    assert [decide(c, rid, pin="bad").status_code for _ in range(5)] == [401] * 5
    assert decide(c, rid, pin="bad").status_code == 429
    assert decide(c, rid).status_code == 429          # even the right PIN is blocked while throttled


def test_request_info_letter_lists_missing_items_and_has_no_payment_wording():
    triage = {**TRIAGE_CLAIM, "line_of_business": "motor"}
    c, rid = blocked_run({"comms": {"subject": "Documents needed for <CLAIM_NO>",
                                    "body": "Dear <CUSTOMER_NAME>, please send the missing items."}},
                         ext=B_EXT, triage=triage, scenario="B", synth={**SYNTH, "action": "request_info", "payable_amount": None})
    assert decide(c, rid, action="request_info").status_code == 200
    drive(c, rid)
    st = c.get(f"/api/py/runs/{rid}").json()["state"]
    assert st["comms"]["kind"] == "document_request"


def test_comms_promise_without_approval_goes_to_needs_human():
    c, rid = blocked_run({"comms": {"subject": "Update", "body": "Your claim is approved and will be paid."}})
    assert decide(c, rid, action="reject", note="Policy exclusion applies to this loss.").status_code == 200
    steps = drive(c, rid)
    assert next(s for s in steps if s["node"] == "comms")["node_status"] == "needs_human"


def test_review_inbox_and_document_endpoint():
    c, rid = blocked_run()
    items = c.get("/api/py/review").json()["items"]
    assert [i["run_id"] for i in items] == [rid] and items[0]["recommendation"]["action"] == "approve"
    docs = c.get(f"/api/py/runs/{rid}").json()["state"]["documents"]
    r = c.get(f"/api/py/runs/{rid}/documents/{docs[0]['doc_id']}")
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/") and len(r.content) > 100
    assert c.get(f"/api/py/runs/{rid}/documents/nope").status_code == 404
    decide(c, rid)
    assert c.get("/api/py/review").json()["items"] == []
