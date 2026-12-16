import type { MeterRow } from "@/lib/runView";

const fmt = (n: number) => n.toLocaleString("en-IN");

/** Tokens used by this run per model against that model's TPM cap (UI_UX §3 header meters). */
export function TokenBars({ rows, totalCost }: { rows: MeterRow[]; totalCost: number }) {
  const tokens = rows.reduce((a, r) => a + r.tokens, 0);
  const calls = rows.reduce((a, r) => a + r.calls, 0);
  return (
    <section aria-label="Token use by model" className="grid gap-x-6 gap-y-2 border-b border-rule bg-panel px-4 py-3 sm:px-8 [grid-template-columns:repeat(auto-fit,minmax(min(100%,210px),1fr))]">
      {rows.map((r) => (
        <div key={r.id} className="text-[13px]" data-testid={`meter-${r.label}`}>
          <div className="flex justify-between gap-2">
            <b className="font-mono font-semibold">{r.label}</b>
            <span>{fmt(r.tokens)} tok · {r.calls} call{r.calls === 1 ? "" : "s"}</span>
          </div>
          <div className="mt-1 h-1.5 overflow-hidden rounded bg-rule" role="meter" aria-label={`${r.label} tokens`} aria-valuemin={0} aria-valuemax={r.cap} aria-valuenow={r.tokens}>
            <i className="block h-full bg-acc transition-[width] duration-300" style={{ width: `${Math.min(100, (r.tokens / r.cap) * 100)}%` }} />
          </div>
        </div>
      ))}
      <div className="text-[13px]">
        <div className="flex justify-between gap-2"><b className="font-semibold">This run</b><span data-testid="run-total">{fmt(tokens)} tokens · {calls} LLM call{calls === 1 ? "" : "s"}</span></div>
        <div className="text-mute">Shadow cost ${totalCost.toFixed(4)} · bars show tokens vs TPM cap</div>
      </div>
    </section>
  );
}
