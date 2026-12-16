"use client";
import { useEffect } from "react";
import { useRunStore } from "@/lib/store";
import { ReviewCard } from "./ReviewCard";

/** Mounts the dialog while the run is blocked, and shows the post-decision toast. */
export function ReviewHost() {
  const run = useRunStore((s) => s.run);
  const open = useRunStore((s) => s.reviewOpen);
  const notice = useRunStore((s) => s.notice);
  useEffect(() => {
    if (!notice) return;
    const t = setTimeout(() => useRunStore.getState().setNotice(null), 6000);
    return () => clearTimeout(t);
  }, [notice]);
  return (
    <>
      {open && run?.status === "awaiting_human" && <ReviewCard run={run} />}
      {notice && <div role="status" data-testid="toast" className="fixed bottom-16 right-4 z-50 rounded-lg border border-ink bg-ink px-4 py-2.5 text-sm text-background shadow-lg">{notice}</div>}
    </>
  );
}
