/** Pure helpers for the review dialog: what to show and whether a decision may be submitted (mirrors api/graph/decision.py). */
import type { ClaimChecks, DecisionAction, Recommendation, RuleCheck, RunResponse } from "./types";

export const MIN_NOTE = 15;

export interface ReviewModel {
  recommendation: Recommendation | null;
  checks: ClaimChecks | null;
  rules: Array<RuleCheck & { mark: "pass" | "warn" | "fail" }>;
  riskPct: number;
  redFlags: string[];
  fields: Array<{ label: string; value: string; confidence: number | null }>;
  docs: Array<{ docId: string; filename: string; isImage: boolean }>;
  maxPayable: number | null;
  /** Support question or complaint: no claim checks, so no amount and no AI recommendation. */
  support: { question: string | null; answer: string; covered: string; confidence: number; citations: string[]; reason: string } | null;
}

const LABELS: Record<string, string> = {
  claimant_name: "Claimant", policy_no: "Policy no.", admission_date: "Admission", discharge_date: "Discharge",
  incident_date: "Incident date", diagnosis_or_damage: "Diagnosis / damage", printed_total: "Printed total",
};

export function getReviewModel(run: RunResponse): ReviewModel {
  const st = run.state as Record<string, unknown>;
  const rec = (st.recommendation as Recommendation | null) ?? null;
  const checks = (st.checks as ClaimChecks | null) ?? null;
  const ext = (st.extraction as Record<string, unknown> | null) ?? null;
  const conf = (ext?.field_confidence as Record<string, number> | undefined) ?? {};
  const fields = ext
    ? Object.entries(LABELS).flatMap(([k, label]) => {
        const v = ext[k];
        if (v === null || v === undefined || v === "") return [];
        const value = k === "printed_total" ? `₹${Number(v).toLocaleString("en-IN")}` : String(v);
        return [{ label, value, confidence: conf[k] ?? null }];
      })
    : [];
  const cov = st.coverage as { answer: string; covered: string; confidence: number; citations: string[] } | null;
  const isSupport = !checks && !rec && !!cov;
  return {
    support: isSupport && cov ? { question: run.state.customer_message, answer: cov.answer, covered: cov.covered, confidence: cov.confidence,
      citations: cov.citations, reason: run.state.flags.length ? run.state.flags.join("; ") : cov.confidence < 0.7 ? "Low confidence answer" : "Complaint" } : null,
    recommendation: rec,
    checks,
    rules: (checks?.rules ?? []).map((r) => ({ ...r, mark: r.passed ? "pass" : r.severity === "block" ? "fail" : "warn" })),
    riskPct: Math.round((checks?.risk_score ?? 0) * 100),
    redFlags: checks?.red_flags ?? [],
    fields,
    docs: run.state.documents.flatMap((d) => (d.doc_id ? [{ docId: d.doc_id, filename: d.filename, isImage: d.mime.startsWith("image/") }] : [])),
    maxPayable: checks?.payable_amount ?? null,
  };
}

export interface DecisionInput { action: DecisionAction | null; note: string; payable: string; pin: string }

/** Field-level errors; an empty object means the form may be submitted. The server re-checks everything. */
export function validateDecision(m: ReviewModel, f: DecisionInput): Record<string, string> {
  const e: Record<string, string> = {};
  if (!f.action) { e.action = "Choose Approve, Request info or Reject."; return e; }
  const overridden = !!m.recommendation && f.action !== m.recommendation.action;
  if (overridden && f.note.trim().length < MIN_NOTE) e.note = `Explain the override in at least ${MIN_NOTE} characters.`;
  if (f.action === "approve" && !m.support) {
    const amt = Number(f.payable.replace(/,/g, ""));
    if (!f.payable.trim() || !Number.isFinite(amt) || amt <= 0) e.payable = "Enter the payable amount.";
    else if (m.maxPayable !== null && amt > m.maxPayable) e.payable = `Cannot exceed the computed payable ₹${m.maxPayable.toLocaleString("en-IN")}.`;
  }
  if (!f.pin.trim()) e.pin = "Enter the officer PIN.";
  return e;
}

export const isOverride = (m: ReviewModel, action: DecisionAction | null) => !!action && !!m.recommendation && action !== m.recommendation.action;
