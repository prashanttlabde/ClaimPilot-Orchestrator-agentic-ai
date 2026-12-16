"use client";
import { FALLBACK, shortModel } from "@/lib/models";
import { NODE_BY_ID } from "@/lib/graph";
import { deriveNodeViews } from "@/lib/runView";
import { useRunStore, type TabKey } from "@/lib/store";
import type { ChatMessage, RunResponse, StepRow } from "@/lib/types";
import { JsonView } from "./JsonView";

const TABS: Array<[TabKey, string]> = [["in", "Input"], ["out", "Output"], ["prompt", "Prompt"], ["model", "Model"], ["logs", "Logs"]];

/** Explanations for nodes that have no generative prompt (shown on the Prompt tab). */
const NO_PROMPT: Record<string, string> = {
  trigger: "No model. POST /api/py/runs creates the run and returns the workflow graph.",
  guard: "No generative prompt.\n1. pii.mask(text) replaces PAN, 12-digit IDs, phone, email and bank account numbers with tokens like <PAN_1>.\n2. Prompt Guard 2 scores each text chunk (at most 3 sampled).\nA score above 0.80 quarantines the run; nothing downstream runs.",
  human_review: "No model. The run blocks here until POST /decision {action, note, payable_amount}.\nIf the action differs from the AI recommendation, a note is required and overridden=true is stored.",
  audit: "No model. Rolls up the run: steps, tokens, shadow cost, the AI recommendation and the human decision.",
};

const text = (c: ChatMessage["content"]) => (typeof c === "string" ? c : c.map((p) => p.text ?? `[${p.note ?? p.type}]`).join("\n"));

function Empty({ children }: { children: React.ReactNode }) {
  return <p className="text-[15px] text-mute">{children}</p>;
}

/** Policy RAG: confidence and clause citations at a glance (M6 acceptance), above the raw JSON. */
function AnswerFacts({ output }: { output: unknown }) {
  const o = output as { confidence?: number; covered?: string; citations?: string[] } | null;
  if (!o || typeof o.confidence !== "number") return null;
  return (
    <div className="mb-3 flex flex-wrap items-center gap-2 text-[13px]" data-testid="answer-facts">
      <span className="rounded-full border border-rule px-2.5 py-0.5">Confidence {Math.round(o.confidence * 100)}%</span>
      <span className="rounded-full border border-rule px-2.5 py-0.5">Covered: {o.covered ?? "unclear"}</span>
      {o.citations?.length ? o.citations.map((c) => <span key={c} className="rounded-full border border-acc bg-accbg px-2.5 py-0.5 font-mono">Clause {c}</span>)
        : <span className="rounded-full border border-amb px-2.5 py-0.5">No clause cited</span>}
    </div>
  );
}

function ModelTab({ step }: { step: StepRow }) {
  const tok = step.prompt_tokens + step.completion_tokens;
  const chain = step.model ? FALLBACK[step.model] ?? [] : [];
  const rows: Array<[string, string]> = [
    ["Model", step.model ?? "none (deterministic)"],
    ["Fallback chain", step.model ? (chain.length ? chain.map(shortModel).join(" → ") : "none → needs_human") : "n/a"],
    ["Fallback used", step.fallback_used ? "yes" : "no"],
    ["Tokens in / out", `${step.prompt_tokens.toLocaleString("en-IN")} / ${step.completion_tokens.toLocaleString("en-IN")} (${tok.toLocaleString("en-IN")})`],
    ["Latency", `${(step.latency_ms / 1000).toFixed(2)} s`],
    ["Shadow cost", `$${step.cost_usd.toFixed(5)}`],
    ["Prompt version", step.prompt_version ?? "n/a"],
    ["Headroom after call", step.headroom
      ? `${step.headroom.remaining_tokens ?? "?"} tokens this minute · ${step.headroom.remaining_requests ?? "?"} requests today`
      : "n/a"],
  ];
  return (
    <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1.5 text-sm">
      {rows.map(([k, v]) => (<div key={k} className="contents"><dt className="text-mute">{k}</dt><dd className="font-mono text-[13px] break-words">{v}</dd></div>))}
    </dl>
  );
}

function LogsTab({ step }: { step: StepRow }) {
  const lines = step.logs?.lines ?? [];
  const attempts = step.logs?.attempts ?? [];
  const body = [
    ...(step.error ? [`ERROR: ${step.error}`] : []),
    ...lines,
    ...attempts.map((a) => `attempt ${shortModel(a.model)} → ${a.outcome}${a.status_code ? ` (${a.status_code})` : ""}${a.detail ? `: ${a.detail}` : ""}`),
  ];
  if (!body.length) body.push("no retries · schema valid on first attempt");
  return <JsonView value={body} label="Logs" />;
}

function PromptTab({ id, step }: { id: string; step: StepRow | null }) {
  const msgs = step?.input?.messages;
  if (!msgs?.length) return <pre className="whitespace-pre-wrap rounded-lg border border-rule bg-card p-3 font-mono text-[12.5px]">{NO_PROMPT[id] ?? "No prompt recorded for this node."}</pre>;
  return (
    <div className="grid gap-3">
      {step?.prompt_version && <p className="text-sm text-mute">Prompt version <b className="font-mono">{step.prompt_version}</b></p>}
      {msgs.map((m, i) => (
        <div key={i}>
          <div className="mb-1 text-xs font-semibold uppercase tracking-wide text-mute">{m.role}</div>
          <pre className="max-h-72 overflow-auto whitespace-pre-wrap break-words rounded-lg border border-rule bg-card p-3 font-mono text-[12.5px]">{text(m.content)}</pre>
        </div>
      ))}
    </div>
  );
}

function triggerData(run: RunResponse) {
  const s = run.state;
  return { in: { channel: s.channel, scenario: s.scenario }, out: { claim_no: s.claim_no, files: s.documents.map((d) => d.filename), message: s.customer_message } };
}

/** Right-hand drawer: Input / Output / Prompt / Model & tokens / Logs for the selected node (UI_UX §3). */
export function NodeInspector({ onClose }: { onClose?: () => void }) {
  const run = useRunStore((s) => s.run);
  const selected = useRunStore((s) => s.selected);
  const tab = useRunStore((s) => s.tab);
  const setTab = useRunStore((s) => s.setTab);
  const running = useRunStore((s) => s.running);
  const def = selected ? NODE_BY_ID[selected] : null;
  const view = selected && run ? deriveNodeViews(run, running)[selected] : null;
  const step = view?.step ?? null;

  let body: React.ReactNode;
  if (!def || !run || !view) {
    body = <Empty>Nothing selected yet. Click a node, or press Step and watch the one that lights up.</Empty>;
  } else if (tab === "prompt") {
    body = <PromptTab id={def.id} step={step} />;
  } else if (def.id === "trigger") {
    const t = triggerData(run);
    body = tab === "in" ? <JsonView value={t.in} /> : tab === "out" ? <JsonView value={t.out} /> : tab === "model" ? <Empty>No model.</Empty> : <JsonView value={["run created"]} label="Logs" />;
  } else if (!step) {
    body = <Empty>{view.status === "skipped" ? "The boss's plan skipped this node in this run." : "This node has not run yet. Press Step until it lights up."}</Empty>;
  } else if (tab === "in") {
    body = <JsonView value={step.input?.slice ?? { note: "No input slice recorded." }} />;
  } else if (tab === "out") {
    body = step.status === "blocked" ? <Empty>Waiting for the claims officer to decide.</Empty> : (
      <>
        {def.id === "policy_rag" && <AnswerFacts output={step.output} />}
        <JsonView value={step.output ?? { note: "No output." }} />
      </>
    );
  } else if (tab === "model") {
    body = <ModelTab step={step} />;
  } else {
    body = <LogsTab step={step} />;
  }

  return (
    <aside aria-live="polite" aria-label="Node inspector" className="bg-panel px-5 py-4" data-testid="inspector">
      <div className="flex items-start justify-between gap-2">
        <h2 className="text-[28px]" data-testid="inspector-title">{def?.title ?? "Node inspector"}</h2>
        {def && onClose && <button type="button" onClick={onClose} className="min-h-9 rounded-lg border border-rule px-3 text-sm" aria-label="Close inspector">Esc</button>}
      </div>
      <p className="mb-3 mt-1 text-sm text-mute">
        {def ? `${def.model}${step ? ` · ${(step.latency_ms / 1000).toFixed(1)} s` : view ? ` · ${view.chip}` : ""}` : "Input, output, prompt, model and tokens for any node."}
      </p>
      <div role="tablist" className="mb-3 flex flex-wrap gap-1 border-b border-rule">
        {TABS.map(([k, label]) => (
          <button key={k} role="tab" type="button" aria-selected={tab === k} onClick={() => setTab(k)}
            className={`min-h-11 border-b-2 px-2.5 text-sm ${tab === k ? "border-acc font-semibold text-ink" : "border-transparent text-mute"}`}>
            {label}
          </button>
        ))}
      </div>
      <div>{body}</div>
    </aside>
  );
}
