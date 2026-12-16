"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { CostPanel, Evals, Fallbacks, Latency, Meters, Overrides } from "@/components/observability/Panels";
import { api } from "@/lib/api";
import { headline, type Observability } from "@/lib/observability";

/** Observability (UI_UX §6): the title states the finding; every panel is an aggregate over real runs. */
export default function ObservabilityPage() {
  const [o, setO] = useState<Observability | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api.observability().then(setO).catch((e) => setError(e instanceof Error ? e.message : String(e))); }, []);
  return (
    <div className="mx-auto max-w-[1180px] px-4 py-8 sm:px-8">
      <p className="text-sm text-mute"><Link href="/" className="hover:underline">ClaimPilot</Link> ▸ Observability</p>
      <h1 className="mt-1 text-4xl" data-testid="obs-title">{o ? headline(o) : "Loading numbers…"}</h1>
      {o && <p className="mt-1 text-[13px] text-mute">Updated {new Date(o.as_of).toLocaleTimeString()} · counts include eval runs except where noted</p>}
      {error && <p role="alert" className="mt-4 text-red">Could not load observability data: {error}</p>}
      {o && (
        <div className="mt-6 grid gap-4 lg:grid-cols-2">
          <Meters o={o} />
          <div className="space-y-4"><Evals o={o} /></div>
          <Latency o={o} />
          <CostPanel o={o} />
          <Overrides o={o} />
          <Fallbacks o={o} />
        </div>
      )}
    </div>
  );
}
