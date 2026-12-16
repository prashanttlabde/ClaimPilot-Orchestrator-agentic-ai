"use client";
import { useEffect } from "react";
import { useModeStore } from "@/lib/mode";

/** Live / Replay switch. Replay uses recorded runs: no model calls, no quota, never labelled "Live". */
export function ModeBar() {
  const { replay, setReplay, liveAvailable, explicit, loaded, recordings, init } = useModeStore();
  useEffect(() => { void init(); }, [init]);
  return (
    <div className="mb-6 rounded-xl border border-rule bg-card p-4" data-testid="mode-bar">
      <label className="flex min-h-11 cursor-pointer items-center gap-3 text-[15px] font-semibold">
        <input type="checkbox" role="switch" checked={replay} onChange={(e) => setReplay(e.target.checked)} className="size-5 accent-[var(--acc)]" />
        Replay mode
        <span className="rounded-full border border-rule px-2.5 py-0.5 text-[12px] font-normal" data-testid="mode-label">{replay ? "▶ Replay: recorded runs" : "● Live: real model calls"}</span>
      </label>
      <p className="mt-1 text-[14px] text-mute">
        {replay ? `Plays ${recordings.length} recorded runs with their original timings. No model calls, no daily quota used.`
          : "Each run makes real calls to Groq models on a free-tier quota."}
      </p>
      {loaded && !liveAvailable && (
        <p role="status" className="mt-2 text-[14px] text-amb" data-testid="quota-note">
          Today&apos;s free-tier quota is nearly used up{!explicit ? ", so Replay mode was switched on for you" : ""}. Live runs may be slow or fall back to other models.
        </p>
      )}
    </div>
  );
}
