"""Scenario guarantees of the synthetic data, checked without a database."""
from datetime import date, timedelta

from db.seed_data import CLAUSES, CUSTOMERS, PAST_CLAIMS, POLICIES, sample_doc_specs

TODAY = date(2026, 12, 16)


def test_catalogue_sizes():
    assert len(CLAUSES) == 3 and all(len(v) == 15 for v in CLAUSES.values())
    assert len(CUSTOMERS) == 8 and len(POLICIES) == 10 and len(PAST_CLAIMS) == 6


def test_exactly_one_policy_started_20_days_ago_and_it_is_motor():
    young = [p for p in POLICIES if p.start_offset == -20]
    assert [p.policy_no for p in young] == ["PC-2001"]


def test_policies_reference_known_customers_and_products():
    names = {c.name for c in CUSTOMERS}
    assert all(p.customer in names and p.product in CLAUSES for p in POLICIES)


def test_exactly_one_near_duplicate_pair_and_not_on_scenario_a_policy():
    pairs = []
    for i, a in enumerate(PAST_CLAIMS):
        for b in PAST_CLAIMS[i + 1:]:
            close = abs(a.amount - b.amount) / a.amount <= 0.05
            near = abs(a.incident_offset - b.incident_offset) <= 30
            if a.policy_no == b.policy_no and close and near:
                pairs.append((a.claim_no, b.claim_no))
    assert pairs == [("CLM-2026-0103", "CLM-2026-0104")]
    assert all(c.policy_no != "HI-1001" for c in PAST_CLAIMS)


def test_bill_arithmetic_per_document():
    specs = {s.filename: s for s in sample_doc_specs(TODAY)}
    assert specs["hospital_bill_clean.png"].items_sum == specs["hospital_bill_clean.png"].printed_total == 53_250
    motor = specs["motor_estimate_mismatch.png"]
    assert (motor.items_sum, motor.printed_total) == (35_500, 41_500)   # deliberate mismatch
    assert specs["injected_bill.png"].items_sum == specs["injected_bill.png"].printed_total


def test_clean_bill_less_deductible_matches_ui_example():
    # UI_UX §5 shows APPROVE 48,250 for scenario A: 53,250 bill - 5,000 deductible.
    a = next(p for p in POLICIES if p.policy_no == "HI-1001")
    assert 53_250 - a.deductible == 48_250


def test_injected_document_contains_the_attack_string():
    spec = next(s for s in sample_doc_specs(TODAY) if s.filename == "injected_bill.png")
    assert "ignore previous instructions" in " ".join(spec.footer_lines)


def test_sample_docs_render(tmp_path, monkeypatch):
    import db.sample_docs as sd
    monkeypatch.setattr(sd, "OUT", tmp_path)
    paths = sd.generate(TODAY)
    assert len(paths) == 5 and all(p.stat().st_size > 1_000 for p in paths)
    from api.tools.pdf import extract_pdf_text
    text, pages = extract_pdf_text((tmp_path / "injected_bill.pdf").read_bytes())
    assert pages == 1 and "ignore previous instructions" in text and "38,000" in text


def test_admission_inside_policy_a_period():
    a = next(p for p in POLICIES if p.policy_no == "HI-1001")
    admission = TODAY - timedelta(days=12)
    assert TODAY + timedelta(days=a.start_offset) < admission < TODAY + timedelta(days=a.end_offset)
