"use client";
import Link from "next/link";
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { evalSummary, fmtCost, meterLevel, overrideRate, pct, seconds, type Observability } from "@/lib/observability";

const ACC = "var(--acc)";
const GRID = "var(--rule)";
const TICK = { fontSize: 12, fill: "var(--mute)" };
const LEVEL_TEXT = { ok: "", warn: "Getting full", high: "Nearly out" } as const;
const LEVEL_COLOR = { ok: "var(--acc)", warn: "var(--amb)", high: "var(--red)" } as const;

export function Panel({ title, note, children, id }: { title: string; note?: string; children: React.ReactNode; id?: string }) {
  return (
    <section aria-labelledby={id} className="rounded-xl border border-rule bg-card p-4">
      <h2 id={id} className="text-xl font-semibold">{title}</h2>
      {note && <p className="mb-3 mt-0.5 text-[13px] text-mute">{note}</p>}
      {children}
    </section>
  );
}

function Bar1({ label, used, cap, unit }: { label: string; used: number; cap: number; unit: string }) {
  const p = pct(used, cap);
  const lvl = meterLevel(p);
  return (
    <div className="mb-1.5" data-testid="meter-row">
      <div className="flex justify-between text-[13px]">
        <span className="text-mute">{label}</span>
        <span className="font-mono">{used.toLocaleString("en-IN")} / {cap.toLocaleString("en-IN")} {unit} · {p}%{LEVEL_TEXT[lvl] ? ` · ${LEVEL_TEXT[lvl]}` : ""}</span>
      </div>
      <div className="mt-1 h-1.5 rounded-full bg-rule" role="meter" aria-label={`${label} used`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={p}>
        <div className="h-1.5 rounded-full" style={{ width: `${Math.max(p, used > 0 ? 1 : 0)}%`, background: LEVEL_COLOR[lvl] }} />
      </div>
    </div>
  );
}

export function Meters({ o }: { o: Observability }) {
  return (
    <Panel id="meters" title="Daily caps by model" note={`Free-tier requests and tokens used on ${o.day} (UTC) against the daily limit.`}>
      <div className="space-y-4">
        {o.meters.map((m) => (
          <div key={m.model}>
            <p className="mb-1 font-mono text-[13px] font-semibold">{m.model.split("/").pop()}</p>
            <Bar1 label="Requests" used={m.requests} cap={m.rpd} unit="req" />
            <Bar1 label="Tokens" used={m.tokens} cap={m.tpd} unit="tok" />
          </div>
        ))}
      </div>
    </Panel>
  );
}

function TableView({ head, rows }: { head: string[]; rows: Array<Array<string | number>> }) {
  return (
    <details className="mt-2 text-[13px]">
      <summary className="cursor-pointer text-mute">Table view</summary>
      <table className="mt-2 w-full text-left"><thead><tr>{head.map((h) => <th key={h} className="pr-3 font-semibold">{h}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j} className="pr-3 font-mono">{c}</td>)}</tr>)}</tbody></table>
    </details>
  );
}

export function Latency({ o }: { o: Observability }) {
  const data = o.latency.map((l) => ({ node: l.node.replace("_", " "), p50: +(l.p50 / 1000).toFixed(2), p95: +(l.p95 / 1000).toFixed(2) }));
  return (
    <Panel id="latency" title="Latency per node" note="Median (p50) and slow-case (p95) seconds per node, from every recorded step. Doc Reader is the vision call.">
      {data.length === 0 ? <p className="text-mute">No steps recorded yet.</p> : (
        <figure aria-label="Latency per node, p50 and p95 in seconds">
          <ResponsiveContainer width="100%" height={Math.max(180, data.length * 38)}>
            <BarChart data={data} layout="vertical" margin={{ left: 12, right: 16 }}>
              <CartesianGrid stroke={GRID} horizontal={false} />
              <XAxis type="number" tick={TICK} unit="s" axisLine={false} tickLine={false} />
              <YAxis type="category" dataKey="node" tick={TICK} width={92} axisLine={false} tickLine={false} />
              <Tooltip formatter={(v) => `${v}s`} cursor={{ fill: "var(--panel)" }} />
              <Legend />
              <Bar dataKey="p50" name="p50" isAnimationActive={false} fill={ACC} radius={[0, 4, 4, 0]} barSize={10} />
              <Bar dataKey="p95" name="p95" isAnimationActive={false} fill={ACC} fillOpacity={0.4} radius={[0, 4, 4, 0]} barSize={10} />
            </BarChart>
          </ResponsiveContainer>
        </figure>
      )}
      <TableView head={["Node", "p50", "p95", "steps"]} rows={o.latency.map((l) => [l.node, seconds(l.p50), seconds(l.p95), l.n])} />
    </Panel>
  );
}

export function CostPanel({ o }: { o: Observability }) {
  const data = o.per_run.map((r, i) => ({ n: i + 1, cost: r.cost, tokens: r.tokens }));
  return (
    <Panel id="cost" title="Shadow cost per run" note={`What each run would cost at paid prices (the free tier charges nothing). Average ${o.avg_tokens_per_run?.toLocaleString("en-IN") ?? 0} tokens per run. Prices are indicative.`}>
      {data.length < 2 ? <p className="text-mute">Needs at least two runs.</p> : (
        <figure aria-label="Shadow cost in US dollars for each of the last runs">
          <ResponsiveContainer width="100%" height={200}>
            <LineChart data={data} margin={{ left: 4, right: 12, top: 8 }}>
              <CartesianGrid stroke={GRID} vertical={false} />
              <XAxis dataKey="n" tick={TICK} axisLine={false} tickLine={false} label={{ value: "run (oldest to newest)", position: "insideBottom", offset: -2, fontSize: 12, fill: "var(--mute)" }} height={34} />
              <YAxis tick={TICK} width={56} tickFormatter={(v) => `$${v}`} axisLine={false} tickLine={false} />
              <Tooltip formatter={(v, k) => (k === "cost" ? fmtCost(Number(v)) : v)} labelFormatter={(n) => `Run ${n}`} />
              <Line type="monotone" isAnimationActive={false} dataKey="cost" name="cost" stroke={ACC} strokeWidth={2} dot={false} activeDot={{ r: 5 }} />
            </LineChart>
          </ResponsiveContainer>
        </figure>
      )}
      <TableView head={["Run", "Tokens", "Shadow cost"]} rows={o.per_run.map((r, i) => [i + 1, r.tokens, fmtCost(r.cost)])} />
    </Panel>
  );
}

export function Overrides({ o }: { o: Observability }) {
  const rate = overrideRate(o.overrides);
  return (
    <Panel id="overrides" title="Human override rate" note="How often the officer chose differently from the AI. Eval-harness decisions are excluded.">
      <p className="text-4xl" data-testid="override-rate">{rate === null ? "No decisions yet" : `${rate}%`}</p>
      {rate !== null && <p className="text-[13px] text-mute">{o.overrides.overridden} of {o.overrides.decisions} decisions overrode the AI</p>}
      {o.overrides.reasons.length > 0 && (
        <ul className="mt-3 space-y-1 text-[14px]">{o.overrides.reasons.map((r) => <li key={r.note}><span className="font-mono text-xs">×{r.count}</span> {r.note}</li>)}</ul>
      )}
    </Panel>
  );
}

export function Fallbacks({ o }: { o: Observability }) {
  const f = o.fallbacks;
  return (
    <Panel id="fallbacks" title="Fallback events" note="A call served by a different model because the first choice was rate-limited or full.">
      <p className="text-4xl" data-testid="fallback-count">{f.total}</p>
      <p className="text-[13px] text-mute">of {f.llm_steps} model-backed steps{f.llm_steps ? ` (${Math.round((f.total / f.llm_steps) * 100)}%)` : ""}</p>
      {f.events.length > 0 && (
        <table className="mt-3 w-full text-left text-[14px]"><thead><tr><th className="font-semibold">Wanted</th><th className="font-semibold">Used</th><th className="text-right font-semibold">Count</th></tr></thead>
          <tbody>{f.events.map((e, i) => <tr key={i}><td className="font-mono text-xs">{e.requested?.split("/").pop() ?? "?"}</td><td className="font-mono text-xs">{e.used.split("/").pop()}</td><td className="text-right font-mono">{e.count}</td></tr>)}</tbody></table>
      )}
    </Panel>
  );
}

export function Evals({ o }: { o: Observability }) {
  const sum = evalSummary(o.evals);
  const types = Object.entries(o.evals.by_type);
  return (
    <Panel id="evals" title="Evaluation pass rate" note="12 golden cases run through the real executor. Run: python -m api.evals.run">
      {sum.total === 0 ? <p className="text-mute">No eval run yet.</p> : (
        <>
          <p className="text-4xl" data-testid="eval-rate">{sum.passed}/{sum.total} <span className="text-lg text-mute">cases pass</span></p>
          <p className="text-[13px] text-mute">Last run {sum.at ? new Date(sum.at).toLocaleString() : "never"}</p>
          <table className="mt-3 w-full text-left text-[14px]"><thead><tr><th className="font-semibold">Case type</th><th className="text-right font-semibold">Passed</th></tr></thead>
            <tbody>{types.map(([t, v]) => <tr key={t}><td>{t.replace("_", " ")}</td><td className="text-right font-mono">{v.passed}/{v.total}</td></tr>)}</tbody></table>
          <ul className="mt-4 space-y-1 text-[14px]" aria-label="Eval cases">
            {o.evals.cases.map((c) => (
              <li key={c.id} className="flex flex-wrap items-baseline gap-x-2">
                <span className={`w-12 text-[12px] font-semibold ${c.passed ? "text-acc" : "text-red"}`}>{c.passed ? "✓ pass" : "✕ FAIL"}</span>
                {c.run_id ? <Link href={`/run/${c.run_id}`} className="underline-offset-2 hover:underline">{c.name}</Link> : c.name}
                <span className="font-mono text-xs text-mute">{c.tokens.toLocaleString("en-IN")} tok · {seconds(c.latency_ms)}</span>
                {c.rerun_of && <span className="text-[12px] text-amb" data-testid="rerun-tag">re-run after fixing the case; first attempt failed: {c.rerun_of.failed_checks.join(", ") || "n/a"}</span>}
                {!c.passed && c.failed.length > 0 && <span className="text-[12px] text-red">failed: {c.failed.join(", ")}</span>}
              </li>
            ))}
          </ul>
        </>
      )}
      {o.evals.history.length > 1 && <TableView head={["Eval run", "Passed", "Total"]} rows={o.evals.history.map((h) => [new Date(h.at).toLocaleString(), h.passed, h.total])} />}
    </Panel>
  );
}
