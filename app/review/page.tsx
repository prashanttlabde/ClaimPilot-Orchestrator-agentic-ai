"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { ReviewItem } from "@/lib/types";

/** Review inbox (UI_UX §2): runs blocked on a claims officer, newest first. */
export default function ReviewInbox() {
  const [items, setItems] = useState<ReviewItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api.listReview().then((r) => setItems(r.items)).catch((e) => setError(String(e.message ?? e))); }, []);
  return (
    <div className="mx-auto max-w-3xl px-4 py-8 sm:px-8">
      <p className="text-sm text-mute"><Link href="/" className="hover:underline">ClaimPilot</Link> ▸ Review inbox</p>
      <h1 className="mt-1 text-4xl">Review inbox</h1>
      <p className="mt-1 text-[15px] text-mute">Runs waiting for a claims officer. Open one to see the evidence and record a decision.</p>
      {error && <p role="alert" className="mt-4 text-red">Could not load the inbox: {error}</p>}
      {items && items.length === 0 && <p className="mt-6 rounded-lg border border-rule p-4">Nothing is waiting. Run scenario A or B from the home page to create a case.</p>}
      <ul className="mt-6 space-y-2">
        {items?.map((i) => (
          <li key={i.run_id}>
            <Link href={`/run/${i.run_id}`} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-rule bg-card px-4 py-3 hover:border-acc">
              <span><b>{i.claim_no}</b> <span className="text-mute">· Scenario {i.scenario}</span></span>
              <span className="text-sm">AI: {i.recommendation ? i.recommendation.action.replace("_", " ") : "none"}{i.flags.length ? ` · ${i.flags.length} flag(s)` : ""}</span>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
