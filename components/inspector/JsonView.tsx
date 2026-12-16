"use client";
import { useState } from "react";

/** Pretty / raw JSON with a Copy button (UI_UX §3 Output tab). */
export function JsonView({ value, label = "JSON" }: { value: unknown; label?: string }) {
  const [raw, setRaw] = useState(false);
  const [copied, setCopied] = useState<"idle" | "ok" | "fail">("idle");
  const text = raw ? JSON.stringify(value) : JSON.stringify(value, null, 2);
  async function copy() {
    try { await navigator.clipboard.writeText(JSON.stringify(value, null, 2)); setCopied("ok"); }
    catch { setCopied("fail"); }
  }
  return (
    <div>
      <pre aria-label={label} className="max-h-[430px] overflow-auto whitespace-pre-wrap break-words rounded-lg border border-rule bg-card p-3 font-mono text-[12.5px] leading-relaxed">{text}</pre>
      <div className="mt-2 flex gap-2">
        <button type="button" onClick={copy} className="min-h-9 rounded-lg border border-rule bg-card px-3 text-sm font-semibold">
          {copied === "ok" ? "Copied" : copied === "fail" ? "Select and copy" : "Copy"}
        </button>
        <button type="button" aria-pressed={raw} onClick={() => setRaw((r) => !r)} className="min-h-9 rounded-lg border border-rule bg-card px-3 text-sm">
          {raw ? "Pretty" : "Raw"}
        </button>
      </div>
    </div>
  );
}
