"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { api } from "@/lib/api";
import { recordingFor, useModeStore } from "@/lib/mode";
import { SCENARIOS } from "@/lib/scenarios";

const COST: Record<string, string> = {
  A: "≈ 10 LLM calls · 4 models", B: "≈ 10 LLM calls · 4 models",
  C: "1 Guard call · nothing else runs", D: "≈ 6 LLM calls · 3 models",
};

/** Four scenario cards (UI_UX §2). Starting one creates a run on the server and opens its canvas. */
export function ScenarioCards() {
  const router = useRouter();
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const { replay, recordings } = useModeStore();

  async function start(key: string) {
    setBusy(key); setError(null);
    if (replay) {                                   // Replay: open the recording, no run is created and no model is called
      const rec = recordingFor(recordings, key);
      if (!rec) { setError(`No recording for scenario ${key} yet.`); setBusy(null); return; }
      router.push(`/run/${rec.run_id}?replay=1`);
      return;
    }
    try {
      const { run_id } = await api.createRun(key);
      router.push(`/run/${run_id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBusy(null);
    }
  }

  return (
    <div>
      <ul className="grid gap-4 sm:grid-cols-2">
        {SCENARIOS.map((s) => (
          <li key={s.key} className="flex flex-col rounded-xl border border-rule bg-card p-4" data-testid={`scenario-${s.key}`}>
            <h3 className="text-lg font-semibold"><span className="text-acc">{s.key}</span> · {s.title}</h3>
            <p className="mt-1 text-[15px] text-mute">{s.blurb}</p>
            {s.thumbs.length > 0 && (
              <div className="mt-3 flex gap-2">
                {/* Plain <img>: tiny synthetic thumbnails served by the API, no optimisation needed. */}
                {s.thumbs.map((t) => (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img key={t} src={api.sampleUrl(t)} alt={`Synthetic sample document: ${t.replace(/_/g, " ").replace(".png", "")}`}
                    className="h-24 w-[4.5rem] rounded border border-rule object-cover object-top" loading="lazy" />
                ))}
              </div>
            )}
            <p className="mt-3 text-sm">{s.expected}</p>
            <p className="mt-1 font-mono text-xs text-mute">{replay ? "recorded · no model calls" : COST[s.key]}</p>
            <button type="button" onClick={() => start(s.key)} disabled={busy !== null}
              className="mt-4 min-h-11 rounded-[10px] bg-acc px-4 text-sm font-semibold text-white disabled:opacity-50">
              {busy === s.key ? "Starting…" : `${replay ? "Replay" : "Start"} scenario ${s.key}`}
            </button>
          </li>
        ))}
      </ul>
      {error && <p role="alert" className="mt-4 text-sm text-red">Could not start the run: {error}</p>}
    </div>
  );
}
