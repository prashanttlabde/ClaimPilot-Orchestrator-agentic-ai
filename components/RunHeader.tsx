"use client";
import Link from "next/link";
import { statusLabel } from "@/lib/runView";
import { useRunStore } from "@/lib/store";
import { TERMINAL } from "@/lib/types";

const TONE = {
  idle: "border-rule", run: "border-acc text-acc", wait: "border-acc bg-acc text-white",
  done: "border-ink bg-ink text-background", bad: "border-red text-red",
} as const;

const SCENARIO_TITLE: Record<string, string> = { A: "Clean health claim", B: "Motor claim with mismatch", C: "Suspicious document", D: "Customer question", U: "Your uploaded documents" };

/** Run title, live/replay badge, status and the Run / Step / Reset controls (UI_UX §3). */
export function RunHeader({ onReset, resetting }: { onReset: () => void; resetting: boolean }) {
  const { run, running, playing, error, mode, play, pause, stepOnce } = useRunStore();
  const status = statusLabel(run, running, error);
  const finished = !!run && TERMINAL.includes(run.status);
  const blocked = run?.status === "awaiting_human";
  const busy = !!running;
  return (
    <header className="border-b border-rule px-4 py-4 sm:px-8">
      <div className="mx-auto flex max-w-[1480px] flex-wrap items-end justify-between gap-x-6 gap-y-3">
        <div>
          <p className="text-sm text-mute"><Link href="/" className="underline-offset-2 hover:underline">ClaimPilot</Link> ▸ Scenario {run?.state.scenario ?? "…"}</p>
          <h1 className="text-4xl" data-testid="run-title">{run ? `Run ${run.state.claim_no}` : "Loading run…"}</h1>
          <p className="mt-1 text-[15px] text-mute">{run ? SCENARIO_TITLE[run.state.scenario] : ""}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="rounded-full border border-rule px-3 py-1.5 text-[13px]" data-testid="mode-badge"
            title={mode === "live" ? "Calls are going to Groq now" : "Recorded run replayed with its original timings"}>
            {mode === "live" ? "● Live" : "▶ Replay"}
          </span>
          <button type="button" onClick={() => (playing ? pause() : void play())} disabled={!run || finished || (blocked && mode === "live" && !playing) || busy && !playing}
            className="min-h-11 rounded-[10px] border border-acc bg-acc px-4 text-sm font-semibold text-white disabled:cursor-not-allowed disabled:opacity-45">
            {playing ? "Pause" : "Run"}
          </button>
          <button type="button" onClick={() => void stepOnce()} disabled={!run || finished || (blocked && mode === "live") || busy || playing}
            className="min-h-11 rounded-[10px] border border-rule bg-card px-4 text-sm font-semibold disabled:cursor-not-allowed disabled:opacity-45">
            Step
          </button>
          <button type="button" onClick={onReset} disabled={!run || resetting}
            className="min-h-11 rounded-[10px] border border-rule bg-card px-4 text-sm font-semibold disabled:opacity-45"
            title={mode === "live" ? "Start a fresh run of this scenario" : "Restart the replay"}>
            Reset
          </button>
          {mode === "replay" && <Link href="/" className="min-h-11 rounded-[10px] border border-rule px-4 py-2.5 text-sm font-semibold" data-testid="exit-replay">Exit replay</Link>}
          <span role="status" data-testid="run-status" className={`whitespace-nowrap rounded-full border px-3 py-1.5 text-[13px] ${TONE[status.tone]}`}>{status.text}</span>
        </div>
      </div>
    </header>
  );
}
