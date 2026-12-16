"""Human decision: the ONLY code path that can resolve a claim (engineering rule 2).

Why a separate module: "boss plans, sub-agents act, humans decide" must be checkable by reading
one file. Agents only write recommendations into state; this function validates the officer's
decision, stores it in `decisions` and unblocks the graph. Rules:
  * the run must be waiting at human_review and have no decision yet;
  * choosing something other than the AI's recommendation is an override and needs a note of
    at least 15 characters (stored in the audit log);
  * approve needs a positive payable amount (no more than the computed payable when known).
"""
from __future__ import annotations

from typing import Any

from api.agents.base import HumanDecision

MIN_NOTE = 15


class DecisionError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def record_decision(store: Any, run_id: str, *, action: str, note: str | None,
                    payable_amount: float | None, officer: str = "claims_officer") -> dict[str, Any]:
    note = (note or "").strip() or None
    with store.locked(run_id) as run:
        s = run.state
        if run.status != "awaiting_human" or s.cursor >= len(s.plan) or s.plan[s.cursor] != "human_review":
            raise DecisionError(409, "This run is not waiting for a decision.")
        if s.decision is not None:
            raise DecisionError(409, "A decision was already recorded for this run.")
        rec = s.recommendation
        overridden = bool(rec and action != rec.action)
        if overridden and (note is None or len(note) < MIN_NOTE):
            raise DecisionError(422, f"Your decision differs from the AI recommendation ({rec.action}); "
                                     f"write an override reason of at least {MIN_NOTE} characters.")
        if action == "approve" and s.checks is not None:          # claims only; a support reply has no amount
            if payable_amount is None or payable_amount <= 0:
                raise DecisionError(422, "Enter the payable amount to approve.")
            cap = s.checks.payable_amount if s.checks else None    # deterministic payable (after deductible and SI)
            if cap is not None and payable_amount > cap:
                raise DecisionError(422, f"Payable amount cannot exceed the computed payable amount ({cap:,.0f}).")
        else:
            payable_amount = None
        decision = HumanDecision(action=action, note=note, payable_amount=payable_amount, overridden=overridden, officer=officer)
        audit_id = run.add_decision({"officer": officer, "ai_recommendation": rec.action if rec else "none",
                                     "action": action, "note": note, "overridden": overridden})
        s.decision = decision
        run.status = "running"            # the graph resumes at human_review -> comms -> audit
        return {"decision": decision.model_dump(), "audit_id": audit_id, "status": run.status}
