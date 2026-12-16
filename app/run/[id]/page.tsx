"use client";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { WorkflowCanvas } from "@/components/canvas/WorkflowCanvas";
import { NodeInspector } from "@/components/inspector/NodeInspector";
import { TokenBars } from "@/components/inspector/TokenBar";
import { ReviewHost } from "@/components/review/ReviewHost";
import { RunHeader } from "@/components/RunHeader";
import { api } from "@/lib/api";
import { modelMeters } from "@/lib/runView";
import { useRunStore } from "@/lib/store";

function Banner({ tone, children }: { tone: "acc" | "red" | "amb"; children: React.ReactNode }) {
  const cls = { acc: "border-acc bg-accbg", red: "border-red", amb: "border-amb" }[tone];
  return <div role="status" className={`mx-auto mt-3 max-w-[1480px] rounded-lg border px-4 py-2.5 text-[15px] ${cls}`}>{children}</div>;
}

export default function RunPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const fit = useRef<() => void>(() => {});
  const [resetting, setResetting] = useState(false);
  const run = useRunStore((s) => s.run);
  const error = useRunStore((s) => s.error);
  const selected = useRunStore((s) => s.selected);
  const mode = useRunStore((s) => s.mode);
  const replayDecision = useRunStore((s) => s.replayDecision);

  useEffect(() => {
    const replay = new URLSearchParams(window.location.search).get("replay") === "1";
    void (replay ? useRunStore.getState().loadReplay(id) : useRunStore.getState().load(id));
    return () => useRunStore.getState().dispose();
  }, [id]);

  // Keyboard (UI_UX §4): Space run/pause, → step, Esc close inspector, F fit view.
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.target as HTMLElement | null)?.closest("input,textarea,select")) return;
      const s = useRunStore.getState();
      if (e.key === " ") { e.preventDefault(); if (s.playing) s.pause(); else void s.play(); }
      else if (e.key === "ArrowRight") { if (!s.playing) void s.stepOnce(); }
      else if (e.key === "Escape") s.select(null);
      else if (e.key.toLowerCase() === "f") fit.current();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  async function reset() {
    if (!run) return;
    if (mode === "replay") { useRunStore.getState().replayReset(); return; }
    setResetting(true);
    try {
      const { run_id } = await api.createRun(run.state.scenario, run.state.scenario === "D" ? run.state.customer_message ?? undefined : undefined);
      router.push(`/run/${run_id}`);
    } catch (e) {
      useRunStore.setState({ error: e instanceof Error ? e.message : String(e) });
    } finally { setResetting(false); }
  }

  const meters = modelMeters(run?.steps ?? []);
  return (
    <>
      <RunHeader onReset={reset} resetting={resetting} />
      <TokenBars rows={meters} totalCost={run?.total_cost_usd ?? 0} />
      {error && (
        <Banner tone="red">
          <b>Something went wrong:</b> {error}{" "}
          {/(429|quota|limit)/i.test(error) && <Link href="/?replay=1" className="underline">Switch to Replay mode</Link>}{" "}
          <button type="button" className="ml-2 underline" onClick={() => { useRunStore.setState({ error: null }); void useRunStore.getState().refresh(); }}>Dismiss and reload</button>
        </Banner>
      )}
      {mode === "replay" && (
        <Banner tone="amb"><b>Replay of a recorded run.</b> No model is being called; steps appear with their recorded timings (capped at 4 s each).</Banner>
      )}
      {run?.status === "awaiting_human" && mode === "replay" && (
        <Banner tone="acc"><b>Waiting for the claims officer (recorded).</b> In the recording the officer decided{" "}
          <b data-testid="recorded-decision">{replayDecision()?.action?.replace("_", " ") ?? "…"}</b>{replayDecision()?.overridden ? " (overriding the AI)" : ""}. Press Run to continue.</Banner>
      )}
      {run?.status === "awaiting_human" && mode === "live" && (
        <Banner tone="acc"><b>Waiting for claims officer.</b> Execution is paused here: nothing customer-facing is sent until a human decides.{" "}
          <button type="button" data-testid="open-review" className="ml-2 min-h-9 rounded-lg border border-acc bg-acc px-3 text-sm font-semibold text-white" onClick={() => useRunStore.getState().openReview()}>Open review</button></Banner>
      )}
      {run?.status === "quarantined" && (
        <Banner tone="red"><b>Quarantined at the Guard.</b> Injection-like text was detected, so no downstream model read this document.</Banner>
      )}
      {run && run.state.flags.length > 0 && (
        <Banner tone="amb"><b>Needs a human:</b> {run.state.flags.join(" · ")}</Banner>
      )}
      <div className="mx-auto mt-3 grid max-w-[1480px] grid-cols-1 border-y border-rule lg:grid-cols-[minmax(0,1fr)_380px]">
        <div className="border-rule lg:border-r">
          <WorkflowCanvas onReady={(f) => { fit.current = f; }} />
          <div className="flex flex-wrap gap-x-4 gap-y-1 px-3 pb-3 text-xs text-mute">
            <span>Solid edge: data passed</span><span>Dashed: alternate route</span>
            <span>Faded node: skipped by the boss&apos;s plan</span><span>Keys: Space run, → step, F fit, Esc close</span>
          </div>
        </div>
        <NodeInspector onClose={selected ? () => useRunStore.getState().select(null) : undefined} />
      </div>
      <div className="mx-auto flex max-w-[1480px] flex-wrap items-center gap-2 px-4 py-3.5 text-[13px] sm:px-8" data-testid="timeline">
        <b className="mr-1">Timeline</b>
        {run?.steps.length ? run.steps.filter((s) => s.status !== "skipped").map((s, i) => (
          <span key={i} className="rounded-full border border-rule bg-card px-2.5 py-0.5">
            {s.node_id.replace("_", " ")} {s.status === "blocked" ? "waiting" : `${(s.latency_ms / 1000).toFixed(1)}s`}
          </span>
        )) : <span className="rounded-full border border-rule bg-card px-2.5 py-0.5">No steps yet</span>}
      </div>
      <ReviewHost />
    </>
  );
}
