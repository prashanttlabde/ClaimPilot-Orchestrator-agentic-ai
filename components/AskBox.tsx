"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { api } from "@/lib/api";
import { useModeStore } from "@/lib/mode";

export const ASK_MAX = 500;
const SUGGESTIONS = ["Is cataract surgery covered in my first policy year?", "What is the waiting period for pre-existing conditions?", "Does my motor policy cover tyre damage?"];

/** "Ask about your policy" (UI_UX §2). Creates a scenario D run with the typed question; the Guard masks PII and scans it first. */
export function AskBox() {
  const router = useRouter();
  const replay = useModeStore((s) => s.replay);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const tooLong = q.length > ASK_MAX;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!q.trim() || tooLong) return;
    setBusy(true); setError(null);
    try {
      const { run_id } = await api.createRun("D", q.trim());
      router.push(`/run/${run_id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="rounded-xl border border-rule bg-card p-4" aria-label="Ask about your policy" data-testid="ask-box">
      <label htmlFor="ask-q" className="text-lg font-semibold">Ask about your policy</label>
      <p className="mt-1 text-[15px] text-mute">Type any coverage question about the synthetic policies. The agents answer from cited clauses; low-confidence answers go to a human.</p>
      <textarea id="ask-q" value={q} onChange={(e) => setQ(e.target.value)} rows={2} placeholder="e.g. Is cataract surgery covered in my first policy year?"
        className="mt-3 w-full rounded-lg border border-rule bg-background px-3 py-2 text-[15px]" aria-describedby="ask-count" />
      <div className="mt-2 flex flex-wrap gap-2">
        {SUGGESTIONS.map((s) => (
          <button key={s} type="button" onClick={() => setQ(s)} className="rounded-full border border-rule px-3 py-1 text-[13px] hover:border-acc">{s}</button>
        ))}
      </div>
      <div className="mt-3 flex items-center justify-between gap-3">
        <span id="ask-count" className={`text-xs ${tooLong ? "text-red" : "text-mute"}`}>{q.length}/{ASK_MAX}</span>
        <button type="submit" disabled={busy || replay || !q.trim() || tooLong} className="min-h-11 rounded-[10px] bg-acc px-4 text-sm font-semibold text-white disabled:opacity-50">
          {busy ? "Starting…" : "Ask"}
        </button>
      </div>
      {replay && <p className="mt-2 text-sm text-mute">Free-text questions need Live mode. Switch off Replay above, or replay scenario D.</p>}
      {error && <p role="alert" className="mt-2 text-sm text-red">Could not start the run: {error}</p>}
    </form>
  );
}
