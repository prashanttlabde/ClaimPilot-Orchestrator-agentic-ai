"use client";
import { useEffect, useRef } from "react";
import { getReviewModel } from "@/lib/review";
import { useRunStore } from "@/lib/store";
import type { RunResponse } from "@/lib/types";
import { DecisionBar } from "./DecisionBar";
import { EvidencePanel } from "./EvidencePanel";

const ACTION_LABEL = { approve: "Approve", reject: "Reject", request_info: "Request info" } as const;

/** Modal over the canvas. The run is blocked behind it: only a human decision (POST /decision) can resume it. */
export function ReviewCard({ run }: { run: RunResponse }) {
  const close = useRunStore((s) => s.closeReview);
  const decide = useRunStore((s) => s.decide);
  const ref = useRef<HTMLDivElement>(null);
  const m = getReviewModel(run);
  const rec = m.recommendation;

  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null;
    ref.current?.focus();
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") { e.stopPropagation(); close(); return; }
      if (e.key !== "Tab" || !ref.current) return;             // keep focus inside the dialog
      const f = ref.current.querySelectorAll<HTMLElement>("a[href],button:not([disabled]),input,textarea");
      if (!f.length) return;
      const first = f[0], last = f[f.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    }
    document.addEventListener("keydown", onKey, true);
    return () => { document.removeEventListener("keydown", onKey, true); prev?.focus(); };
  }, [close]);

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/50 p-3 sm:p-8" onMouseDown={(e) => { if (e.target === e.currentTarget) close(); }}>
      <div ref={ref} role="dialog" aria-modal="true" aria-labelledby="review-title" tabIndex={-1}
        className="w-full max-w-4xl rounded-xl border border-rule bg-background p-5 shadow-xl outline-none sm:p-6" data-testid="review-dialog">
        <div className="mb-4 flex items-start justify-between gap-4">
          <div>
            <h2 id="review-title" className="text-2xl">Review claim {run.state.claim_no}</h2>
            <p className="text-sm text-mute">A human decides. Nothing customer-facing is sent until you record a decision.</p>
          </div>
          <button type="button" onClick={close} className="min-h-11 rounded-[10px] border border-rule px-3 text-sm">Close</button>
        </div>
        {m.support && (
          <section aria-label="Support answer" className="mb-5 rounded-lg border border-acc bg-accbg p-4" data-testid="support-card">
            <p className="text-sm text-mute">Why a human is asked: {m.support.reason}</p>
            {m.support.question && <p className="mt-1 text-[15px]"><b>Customer:</b> {m.support.question}</p>}
            <p className="mt-2 text-[15px]"><b>Drafted answer:</b> {m.support.answer}</p>
            <p className="mt-1 text-sm text-mute">Confidence {Math.round(m.support.confidence * 100)}% · covered: {m.support.covered} · {m.support.citations.length ? `clauses ${m.support.citations.join(", ")}` : "no clause cited"}</p>
          </section>
        )}
        {!rec && !m.support && (
          <p role="note" className="mb-5 rounded-lg border border-amb p-4 text-[15px]">
            No AI recommendation: an earlier step needed a human ({run.state.flags.join("; ") || "see the run flags"}). Decide from the evidence below.
          </p>
        )}
        {rec && (
          <section aria-label="AI recommendation" className="mb-5 rounded-lg border border-acc bg-accbg p-4">
            <p className="text-sm text-mute">AI recommendation</p>
            <p className="text-xl font-semibold" data-testid="ai-rec">
              {ACTION_LABEL[rec.action]}{rec.payable_amount ? ` ₹${rec.payable_amount.toLocaleString("en-IN")}` : ""}
              <span className="ml-2 text-sm font-normal text-mute">confidence {Math.round(rec.confidence * 100)}%</span>
            </p>
            <ul className="mt-2 list-disc pl-5 text-[15px]">{rec.reasons.slice(0, 4).map((r) => <li key={r}>{r}</li>)}</ul>
          </section>
        )}
        <div className="grid gap-6 md:grid-cols-[1.2fr_1fr]">
          <EvidencePanel runId={run.run_id} m={m} />
          <DecisionBar m={m} onSubmit={decide} />
        </div>
      </div>
    </div>
  );
}
