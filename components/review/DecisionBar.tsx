"use client";
import { useState } from "react";
import { isOverride, MIN_NOTE, validateDecision, type ReviewModel } from "@/lib/review";
import type { DecisionAction } from "@/lib/types";

const ACTIONS: Array<[DecisionAction, string]> = [["approve", "Approve"], ["request_info", "Request info"], ["reject", "Reject"]];
const SUPPORT_ACTIONS: Array<[DecisionAction, string]> = [["approve", "Send answer"], ["request_info", "Ask for details"], ["reject", "Hold for follow-up"]];
type Body = { action: DecisionAction; note?: string; payable_amount?: number | null; pin: string };

/** Three equal-weight buttons (no nudging towards the AI), an override note rule that mirrors the server, and the PIN. */
export function DecisionBar({ m, onSubmit }: { m: ReviewModel; onSubmit: (b: Body) => Promise<void> }) {
  const rec = m.recommendation;
  const [action, setAction] = useState<DecisionAction | null>(null);
  const [note, setNote] = useState("");
  const [payable, setPayable] = useState(rec?.action === "approve" && rec.payable_amount ? String(rec.payable_amount) : "");
  const [pin, setPin] = useState("");
  const [touched, setTouched] = useState(false);
  const [busy, setBusy] = useState(false);
  const [serverError, setServerError] = useState<string | null>(null);

  const errors = validateDecision(m, { action, note, payable, pin });
  const override = isOverride(m, action);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setTouched(true);
    if (Object.keys(errors).length || !action) return;
    setBusy(true); setServerError(null);
    try {
      await onSubmit({ action, note: note.trim() || undefined, pin,
        payable_amount: action === "approve" ? Number(payable.replace(/,/g, "")) : null });
    } catch (err) {
      setServerError(err instanceof Error ? err.message : String(err));
    } finally { setBusy(false); }
  }

  const err = (k: string) => (touched && errors[k] ? <p role="alert" className="mt-1 text-[13px] text-red">{errors[k]}</p> : null);
  const field = "mt-1 w-full rounded-lg border border-rule bg-card px-3 py-2 text-[15px]";
  return (
    <form onSubmit={submit} className="space-y-3" aria-label="Decision">
      <div role="group" aria-label="Decision" className="grid grid-cols-3 gap-2">
        {(m.support ? SUPPORT_ACTIONS : ACTIONS).map(([a, label]) => (
          <button key={a} type="button" aria-pressed={action === a} onClick={() => setAction(a)}
            className={`min-h-11 rounded-[10px] border px-3 text-sm font-semibold ${action === a ? "border-ink bg-ink text-background" : "border-rule bg-card"}`}>
            {label}
          </button>
        ))}
      </div>
      {err("action")}
      {action === "approve" && !m.support && (
        <label className="block text-sm font-semibold">Payable amount (₹)
          <input inputMode="numeric" value={payable} onChange={(e) => setPayable(e.target.value)} className={field} />
          {m.maxPayable !== null && <span className="font-normal text-mute">Computed payable: ₹{m.maxPayable.toLocaleString("en-IN")}</span>}
          {err("payable")}
        </label>
      )}
      <label className="block text-sm font-semibold">{override ? "Override reason (required)" : "Note (optional)"}
        <textarea value={note} onChange={(e) => setNote(e.target.value)} rows={2} className={field}
          placeholder={override ? `Why does your decision differ from the AI? At least ${MIN_NOTE} characters.` : ""} />
        {err("note")}
      </label>
      <label className="block text-sm font-semibold">Officer PIN
        <input type="password" autoComplete="off" value={pin} onChange={(e) => setPin(e.target.value)} className={field} />
        {err("pin")}
      </label>
      {serverError && <p role="alert" className="rounded-lg border border-red px-3 py-2 text-[14px] text-red">{serverError}</p>}
      <button type="submit" disabled={busy} className="min-h-11 w-full rounded-[10px] border border-acc bg-acc px-4 text-sm font-semibold text-white disabled:opacity-50">
        {busy ? "Recording…" : "Record decision and resume"}
      </button>
    </form>
  );
}
