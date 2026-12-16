import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DecisionBar } from "@/components/review/DecisionBar";
import { ReviewCard } from "@/components/review/ReviewCard";
import { getReviewModel, validateDecision, type ReviewModel } from "@/lib/review";
import { useRunStore } from "@/lib/store";
import type { RunResponse } from "@/lib/types";
import { run } from "./fixtures";

function blocked(): RunResponse {
  const r = run({ status: "awaiting_human" });
  r.state.documents = [{ doc_id: "d1", filename: "bill.png", mime: "image/png", pages: 1 }, { doc_id: "d2", filename: "x.pdf", mime: "application/pdf", pages: 1 }];
  Object.assign(r.state, {
    recommendation: { action: "approve", payable_amount: 48250, reasons: ["Policy active", "Totals match"], confidence: 0.86 },
    checks: { rules: [
      { rule: "policy_active_on", passed: true, detail: "ok", severity: "block" },
      { rule: "waiting_period_ok", passed: false, detail: "20 days", severity: "block" },
      { rule: "claim_intimated_within_days", passed: false, detail: "late", severity: "warn" }],
      risk_score: 0.12, red_flags: ["Round number"], explanation: "", eligible_amount: 53250, remaining_sum_insured: 500000, payable_amount: 48250 },
    extraction: { claimant_name: "Asha Verma", printed_total: 53250, field_confidence: { printed_total: 0.97 } },
  });
  return r;
}
const m = (): ReviewModel => getReviewModel(blocked());
afterEach(() => { cleanup(); useRunStore.setState({ reviewOpen: false }); });

describe("review model", () => {
  it("derives rule marks, risk, fields and documents", () => {
    const x = m();
    expect(x.rules.map((r) => r.mark)).toEqual(["pass", "fail", "warn"]);
    expect(x.riskPct).toBe(12);
    expect(x.fields).toContainEqual({ label: "Printed total", value: "₹53,250", confidence: 0.97 });
    expect(x.docs.map((d) => [d.docId, d.isImage])).toEqual([["d1", true], ["d2", false]]);
    expect(x.maxPayable).toBe(48250);
  });
});

describe("validateDecision", () => {
  const base = { action: "approve" as const, note: "", payable: "48250", pin: "1" };
  it("accepts the AI's own recommendation without a note", () => expect(validateDecision(m(), base)).toEqual({}));
  it("requires a long-enough note only when overriding", () => {
    expect(validateDecision(m(), { ...base, action: "reject", note: "short" }).note).toBeTruthy();
    expect(validateDecision(m(), { ...base, action: "reject", note: "Exclusion applies to this loss" })).toEqual({});
  });
  it("checks amount, cap and pin", () => {
    expect(validateDecision(m(), { ...base, payable: "" }).payable).toBeTruthy();
    expect(validateDecision(m(), { ...base, payable: "48,251" }).payable).toMatch(/Cannot exceed/);
    expect(validateDecision(m(), { ...base, pin: " " }).pin).toBeTruthy();
    expect(validateDecision(m(), { ...base, action: null }).action).toBeTruthy();
  });
});

describe("DecisionBar", () => {
  it("labels the note as required when overriding and blocks submit without it", async () => {
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    const u = userEvent.setup();
    render(<DecisionBar m={m()} onSubmit={onSubmit} />);
    expect(screen.getByLabelText(/Note \(optional\)/)).toBeInTheDocument();
    await u.click(screen.getByRole("button", { name: "Reject" }));
    expect(screen.getByLabelText(/Override reason \(required\)/)).toBeInTheDocument();
    await u.type(screen.getByLabelText(/Officer PIN/), "4242");
    await u.click(screen.getByRole("button", { name: /Record decision/ }));
    expect(screen.getByRole("alert")).toHaveTextContent(/at least 15 characters/);
    expect(onSubmit).not.toHaveBeenCalled();
    await u.type(screen.getByLabelText(/Override reason/), "Hospital is not on the network list");
    await u.click(screen.getByRole("button", { name: /Record decision/ }));
    expect(onSubmit).toHaveBeenCalledWith({ action: "reject", note: "Hospital is not on the network list", pin: "4242", payable_amount: null });
  });
  it("submits approve with the numeric amount and shows server errors", async () => {
    const onSubmit = vi.fn().mockRejectedValue(new Error("Wrong officer PIN."));
    const u = userEvent.setup();
    render(<DecisionBar m={m()} onSubmit={onSubmit} />);
    await u.click(screen.getByRole("button", { name: "Approve" }));
    expect(screen.getByLabelText(/Payable amount/)).toHaveValue("48250");
    await u.type(screen.getByLabelText(/Officer PIN/), "0000");
    await u.click(screen.getByRole("button", { name: /Record decision/ }));
    expect(onSubmit).toHaveBeenCalledWith({ action: "approve", note: undefined, pin: "0000", payable_amount: 48250 });
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Wrong officer PIN."));
  });
  it("has three equally styled decision buttons", () => {
    render(<DecisionBar m={m()} onSubmit={vi.fn()} />);
    const cls = ["Approve", "Request info", "Reject"].map((n) => screen.getByRole("button", { name: n }).className);
    expect(new Set(cls).size).toBe(1);
  });
});

describe("ReviewCard dialog", () => {
  it("shows the AI recommendation and closes on Escape", async () => {
    useRunStore.setState({ reviewOpen: true });
    render(<ReviewCard run={blocked()} />);
    const dlg = screen.getByRole("dialog");
    expect(dlg).toHaveAttribute("aria-modal", "true");
    expect(screen.getByTestId("ai-rec")).toHaveTextContent("Approve ₹48,250");
    expect(screen.getByTestId("rule-waiting_period_ok")).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    expect(useRunStore.getState().reviewOpen).toBe(false);
  });
});

describe("support review", () => {
  function supportRun(): RunResponse {
    const r = run({ status: "awaiting_human" });
    Object.assign(r.state, { coverage: { answer: "Cataract is covered after 2 years.", covered: "partial", confidence: 0.5, citations: ["4.2"] }, customer_message: "Is cataract covered?", flags: [] });
    return r;
  }
  it("builds a support model with no amount requirement", () => {
    const x = getReviewModel(supportRun());
    expect(x.support).toMatchObject({ confidence: 0.5, citations: ["4.2"], reason: "Low confidence answer" });
    expect(validateDecision(x, { action: "approve", note: "", payable: "", pin: "1" })).toEqual({});
  });
  it("shows the drafted answer and support-specific button labels", () => {
    useRunStore.setState({ reviewOpen: true });
    render(<ReviewCard run={supportRun()} />);
    expect(screen.getByTestId("support-card")).toHaveTextContent("Cataract is covered after 2 years.");
    expect(screen.getByRole("button", { name: "Send answer" })).toBeInTheDocument();
    expect(screen.queryByLabelText(/Payable amount/)).not.toBeInTheDocument();
  });
});
