"use client";
import { api } from "@/lib/api";
import type { ReviewModel } from "@/lib/review";

const MARK = { pass: ["✓", "text-ink"], warn: ["!", "text-amb"], fail: ["✕", "text-red"] } as const;

/** Left column of the review dialog: the documents the agents read, what they extracted, and the rule checks (UI_UX §3 review). */
export function EvidencePanel({ runId, m }: { runId: string; m: ReviewModel }) {
  return (
    <div className="space-y-5">
      {m.docs.length > 0 && (
        <section aria-label="Documents">
          <h3 className="mb-2 text-sm font-semibold">Documents</h3>
          <div className="flex flex-wrap gap-2">
            {m.docs.map((d) => d.isImage ? (
              <a key={d.docId} href={api.docUrl(runId, d.docId)} target="_blank" rel="noreferrer" className="block rounded border border-rule p-1">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={api.docUrl(runId, d.docId)} alt={d.filename} className="h-24 w-auto rounded-sm" />
              </a>
            ) : <a key={d.docId} href={api.docUrl(runId, d.docId)} target="_blank" rel="noreferrer" className="rounded border border-rule px-2 py-1 text-sm underline">{d.filename}</a>)}
          </div>
        </section>
      )}
      {m.fields.length > 0 && (
        <section aria-label="Extracted fields">
          <h3 className="mb-2 text-sm font-semibold">Extracted fields</h3>
          <dl className="grid grid-cols-[auto_1fr_auto] gap-x-3 gap-y-1 text-[14px]">
            {m.fields.map((f) => (
              <div key={f.label} className="contents">
                <dt className="text-mute">{f.label}</dt><dd>{f.value}</dd>
                <dd className="font-mono text-xs text-mute">{f.confidence !== null ? `${Math.round(f.confidence * 100)}%` : ""}</dd>
              </div>
            ))}
          </dl>
        </section>
      )}
      <section aria-label="Rule checks">
        <h3 className="mb-2 text-sm font-semibold">Rule checks <span className="font-normal text-mute">(Python, not the model)</span></h3>
        <ul className="space-y-1 text-[14px]">
          {m.rules.map((r) => (
            <li key={r.rule} className="flex gap-2" data-testid={`rule-${r.rule}`}>
              <span aria-label={r.mark} className={`w-4 shrink-0 font-bold ${MARK[r.mark][1]}`}>{MARK[r.mark][0]}</span>
              <span><span className="font-mono text-xs">{r.rule}</span> <span className="text-mute">{r.detail}</span></span>
            </li>
          ))}
        </ul>
      </section>
      <section aria-label="Risk">
        <h3 className="mb-1 text-sm font-semibold">Risk score {m.riskPct}%</h3>
        {m.redFlags.length ? <ul className="list-disc pl-5 text-[14px]">{m.redFlags.map((f) => <li key={f}>{f}</li>)}</ul> : <p className="text-[14px] text-mute">No red flags.</p>}
      </section>
    </div>
  );
}
