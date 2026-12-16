"""Deterministic claim rules (engineering rule 5: deterministic first, LLM second).

Why Python and not the model: dates, limits, waiting periods, duplicates and bill
arithmetic must be exactly right and testable at the boundary. Each rule is a small
pure function returning a RuleCheck; `evaluate_claim` runs them all. The Claim Checker
LLM only interprets these results and looks for anomalies the rules cannot see.
"""
from __future__ import annotations

from datetime import date

from pydantic import BaseModel

# ── records (what the SQL tools return; kept here so rules have no DB dependency) ──
class PolicyRecord(BaseModel):
    policy_no: str
    product: str
    holder_name: str
    sum_insured: float
    start_date: date
    end_date: date
    waiting_period_days: int
    deductible: float
    status: str


class ClaimRecord(BaseModel):
    claim_no: str
    incident_date: date
    amount_claimed: float
    status: str


class RuleCheck(BaseModel):
    rule: str
    passed: bool
    detail: str
    severity: str  # info | warn | block   (severity applies when the rule FAILS)


class ClaimEvaluation(BaseModel):
    rules: list[RuleCheck]
    eligible_amount: float | None = None
    remaining_sum_insured: float | None = None
    payable_amount: float | None = None


# A failed block rule with one of these names means "the paperwork is wrong, ask for more info";
# any other failed block means an eligibility problem (reject). Used by boss_synth's floor.
DATA_RULES = {"required_fields_present", "policy_found", "line_items_sum_matches_total", "dates_in_order"}


def _chk(rule: str, ok: bool, ok_msg: str, bad_msg: str, severity: str) -> RuleCheck:
    return RuleCheck(rule=rule, passed=ok, detail=ok_msg if ok else bad_msg, severity=severity if not ok else "info")


def policy_active_on(status: str, start: date, end: date, on: date) -> RuleCheck:
    ok = status == "active" and start <= on <= end
    return _chk("policy_active_on", ok, f"Policy active on {on} ({start} to {end}).",
                f"Policy not active on {on} (status={status}, period {start} to {end}).", "block")


def waiting_period_ok(start: date, incident: date, waiting_days: int, severity: str = "block") -> RuleCheck:
    elapsed = (incident - start).days
    ok = elapsed >= waiting_days
    return _chk("waiting_period_ok", ok, f"{elapsed} days since start; waiting period is {waiting_days}.",
                f"Only {elapsed} days since policy start; waiting period is {waiting_days} days.", severity)


def within_sum_insured(amount: float, sum_insured: float, paid_this_period: float) -> RuleCheck:
    remaining = sum_insured - paid_this_period
    ok = amount <= remaining
    return _chk("within_sum_insured", ok, f"Claim {amount:,.0f} within remaining cover {remaining:,.0f}.",
                f"Claim {amount:,.0f} exceeds remaining cover {remaining:,.0f}.", "block")


def line_items_sum_matches_total(items_sum: float, printed_total: float, tolerance: float = 0.01) -> RuleCheck:
    diff = abs(items_sum - printed_total)
    ok = printed_total != 0 and diff / abs(printed_total) <= tolerance
    return _chk("line_items_sum_matches_total", ok,
                f"Items sum {items_sum:,.0f} matches printed total {printed_total:,.0f} (within {tolerance:.0%}).",
                f"Items sum {items_sum:,.0f} differs from printed total {printed_total:,.0f} by {diff:,.0f}.", "block")


def duplicate_claim(history: list[ClaimRecord], amount: float, incident: date,
                    window_days: int = 30, tolerance: float = 0.05) -> RuleCheck:
    """Same policy (history is already that policy's), amount within ±5%, incident within 30 days."""
    for c in history:
        if c.status == "rejected":
            continue
        close = c.amount_claimed != 0 and abs(c.amount_claimed - amount) / c.amount_claimed <= tolerance
        near = abs((c.incident_date - incident).days) <= window_days
        if close and near:
            return RuleCheck(rule="duplicate_claim", passed=False, severity="block",
                             detail=f"Similar to {c.claim_no}: {c.amount_claimed:,.0f} on {c.incident_date}.")
    return RuleCheck(rule="duplicate_claim", passed=True, severity="info", detail="No similar claim in the last 30 days.")


def claim_intimated_within_days(reference: date, submitted_on: date, limit_days: int, label: str) -> RuleCheck:
    days = (submitted_on - reference).days
    ok = days <= limit_days
    return _chk("claim_intimated_within_days", ok, f"Reported {days} days after {label}; limit {limit_days}.",
                f"Reported {days} days after {label}; limit is {limit_days}.", "warn")


def compute_payable(eligible: float, remaining_sum_insured: float, deductible: float) -> float:
    """min(eligible, remaining sum insured) - deductible, never below zero."""
    return max(min(eligible, remaining_sum_insured) - deductible, 0.0)


def evaluate_claim(ext: "ClaimFields", policy: PolicyRecord | None, history: list[ClaimRecord],
                   lob: str, submitted_on: date) -> ClaimEvaluation:
    """Run every rule that the available data allows. Missing data becomes an explicit failed rule."""
    rules: list[RuleCheck] = []
    if policy is None:
        return ClaimEvaluation(rules=[RuleCheck(rule="policy_found", passed=False, severity="block",
                                                detail=f"No policy found for {ext.policy_no!r}.")])
    rules.append(RuleCheck(rule="policy_found", passed=True, severity="info", detail=f"Policy {policy.policy_no} found."))

    event = ext.admission_date or ext.incident_date
    total = ext.printed_total if ext.printed_total is not None else (ext.items_sum or None)
    missing = [n for n, v in (("incident/admission date", event), ("amount", total)) if v is None]
    rules.append(_chk("required_fields_present", not missing, "Date and amount present.",
                      "Missing: " + ", ".join(missing), "block"))
    if missing:
        return ClaimEvaluation(rules=rules)

    rules.append(policy_active_on(policy.status, policy.start_date, policy.end_date, event))
    rules.append(waiting_period_ok(policy.start_date, event, policy.waiting_period_days,
                                   "block" if lob == "health" else "warn"))
    paid = sum(c.amount_claimed for c in history if c.status == "paid"
               and policy.start_date <= c.incident_date <= policy.end_date)
    remaining = policy.sum_insured - paid
    eligible = float(min(ext.items_sum, total)) if ext.items_sum else float(total)
    rules.append(within_sum_insured(eligible, policy.sum_insured, paid))
    if ext.items_sum and ext.printed_total:
        rules.append(line_items_sum_matches_total(ext.items_sum, ext.printed_total))
    rules.append(duplicate_claim(history, eligible, event))
    if lob == "motor":
        rules.append(claim_intimated_within_days(ext.incident_date or event, submitted_on, 7, "the accident"))
    else:
        rules.append(claim_intimated_within_days(ext.discharge_date or event, submitted_on, 30, "discharge"))
    if ext.admission_date and ext.discharge_date:
        ok = ext.admission_date <= ext.discharge_date
        rules.append(_chk("dates_in_order", ok, "Admission is before discharge.", "Discharge is before admission.", "block"))
    if ext.claimant_name:
        a, b = ext.claimant_name.strip().lower(), policy.holder_name.strip().lower()
        rules.append(_chk("claimant_matches_policy_holder", a in b or b in a,
                          "Claimant name matches the policy holder.",
                          f"Claimant {ext.claimant_name!r} differs from holder {policy.holder_name!r}.", "warn"))
    payable = compute_payable(eligible, remaining, policy.deductible)
    rules.append(RuleCheck(rule="deductible_applied", passed=True, severity="info",
                           detail=f"Deductible {policy.deductible:,.0f} subtracted: payable {payable:,.0f}."))
    return ClaimEvaluation(rules=rules, eligible_amount=eligible, remaining_sum_insured=remaining, payable_amount=payable)


class ClaimFields(BaseModel):
    """The slice of an extraction the rules need (decouples rules from agent schemas)."""
    policy_no: str | None = None
    claimant_name: str | None = None
    incident_date: date | None = None
    admission_date: date | None = None
    discharge_date: date | None = None
    items_sum: float = 0.0
    printed_total: float | None = None
