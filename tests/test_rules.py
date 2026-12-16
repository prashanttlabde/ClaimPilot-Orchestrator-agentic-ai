"""One test per rule, including boundary dates and the ±1% / ±5% tolerances."""
from datetime import date, timedelta

from api.tools.rules import (ClaimFields, ClaimRecord, PolicyRecord, claim_intimated_within_days,
                             compute_payable, duplicate_claim, evaluate_claim, line_items_sum_matches_total,
                             policy_active_on, waiting_period_ok, within_sum_insured)

D = date(2026, 12, 16)


def test_policy_active_boundaries():
    s, e = date(2026, 1, 1), date(2026, 12, 31)
    assert policy_active_on("active", s, e, s).passed and policy_active_on("active", s, e, e).passed
    assert not policy_active_on("active", s, e, s - timedelta(days=1)).passed
    assert not policy_active_on("active", s, e, e + timedelta(days=1)).passed
    assert not policy_active_on("expired", s, e, D).passed
    assert policy_active_on("expired", s, e, D).severity == "block"


def test_waiting_period_boundary():
    s = date(2026, 11, 1)
    assert waiting_period_ok(s, s + timedelta(days=30), 30).passed        # exactly 30 days: ok
    bad = waiting_period_ok(s, s + timedelta(days=29), 30)
    assert not bad.passed and bad.severity == "block"
    assert waiting_period_ok(s, s + timedelta(days=29), 30, "warn").severity == "warn"


def test_within_sum_insured():
    assert within_sum_insured(100, 500, 400).passed
    assert not within_sum_insured(101, 500, 400).passed


def test_line_items_total_tolerance_1_percent():
    assert line_items_sum_matches_total(53_250, 53_250).passed
    assert line_items_sum_matches_total(9_950, 10_000).passed             # 0.5% off
    assert line_items_sum_matches_total(9_900, 10_000).passed             # exactly 1%
    assert not line_items_sum_matches_total(9_899, 10_000).passed
    assert not line_items_sum_matches_total(35_500, 41_500).passed


def hist(amount, offset, status="paid"):
    return ClaimRecord(claim_no="C1", incident_date=D + timedelta(days=offset), amount_claimed=amount, status=status)


def test_duplicate_claim_amount_and_window_boundaries():
    assert not duplicate_claim([hist(24_000, -13)], 24_800, D).passed      # within 5% and 30 days
    assert not duplicate_claim([hist(24_000, -30)], 25_200, D).passed      # exactly 5% and exactly 30 days
    assert duplicate_claim([hist(24_000, -31)], 24_000, D).passed          # 31 days apart
    assert duplicate_claim([hist(24_000, -5)], 25_300, D).passed           # >5% apart
    assert duplicate_claim([hist(24_000, -5, "rejected")], 24_000, D).passed   # rejected claims don't count


def test_intimation_limit():
    assert claim_intimated_within_days(D - timedelta(days=7), D, 7, "accident").passed
    r = claim_intimated_within_days(D - timedelta(days=8), D, 7, "accident")
    assert not r.passed and r.severity == "warn"


def test_compute_payable():
    assert compute_payable(53_250, 500_000, 5_000) == 48_250
    assert compute_payable(53_250, 20_000, 5_000) == 15_000     # capped by remaining sum insured
    assert compute_payable(3_000, 500_000, 5_000) == 0          # never negative


def policy(**kw):
    base = dict(policy_no="HI-1", product="Health Indemnity", holder_name="Asha Verma", sum_insured=500_000,
                start_date=D - timedelta(days=400), end_date=D + timedelta(days=330), waiting_period_days=30,
                deductible=5_000, status="active")
    return PolicyRecord(**{**base, **kw})


def fields(**kw):
    base = dict(policy_no="HI-1", claimant_name="Asha Verma", admission_date=D - timedelta(days=12),
                discharge_date=D - timedelta(days=9), items_sum=53_250, printed_total=53_250)
    return ClaimFields(**{**base, **kw})


def test_evaluate_clean_health_claim_has_8_plus_rules_all_passing_and_payable_48250():
    ev = evaluate_claim(fields(), policy(), [], "health", D)
    assert len(ev.rules) >= 8 and all(r.passed for r in ev.rules)
    assert ev.payable_amount == 48_250 and ev.eligible_amount == 53_250


def test_evaluate_motor_mismatch_and_early_policy_flags():
    p = policy(policy_no="PC-1", product="Private Car Package", holder_name="Neha Kulkarni",
               start_date=D - timedelta(days=20), waiting_period_days=30, deductible=2_000)
    f = ClaimFields(policy_no="PC-1", claimant_name="Neha Kulkarni", incident_date=D - timedelta(days=5),
                    items_sum=35_500, printed_total=41_500)
    ev = evaluate_claim(f, p, [], "motor", D)
    failed = {r.rule: r.severity for r in ev.rules if not r.passed}
    assert failed == {"waiting_period_ok": "warn", "line_items_sum_matches_total": "block"}


def test_evaluate_missing_policy_and_missing_fields():
    assert evaluate_claim(fields(), None, [], "health", D).rules[0].rule == "policy_found"
    ev = evaluate_claim(fields(admission_date=None, printed_total=None, items_sum=0), policy(), [], "health", D)
    assert [r.rule for r in ev.rules if not r.passed] == ["required_fields_present"]


def test_recommendation_splits_glued_reasons():
    from api.agents.base import Recommendation
    r = Recommendation(action="request_info", reasons=['Totals differ", "Filed inside waiting period'], confidence=0.8)
    assert r.reasons == ["Totals differ", "Filed inside waiting period"]
    assert Recommendation(action="approve", reasons=["ok"], confidence=0.9).reasons == ["ok"]
