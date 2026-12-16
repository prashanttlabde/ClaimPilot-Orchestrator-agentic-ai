"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { api } from "@/lib/api";
import { useModeStore } from "@/lib/mode";
import { ACCEPT, checkFiles } from "@/lib/upload";

const DEFAULT_MSG = "I would like to file a claim. My documents are attached.";

/** Upload your own (synthetic) documents. The server validates type by content, size and page count before any model runs. */
export function UploadBox() {
  const router = useRouter();
  const replay = useModeStore((s) => s.replay);
  const [files, setFiles] = useState<File[]>([]);
  const [msg, setMsg] = useState(DEFAULT_MSG);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const problems = files.length ? checkFiles(files) : [];

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const errs = checkFiles(files);
    if (errs.length || !msg.trim()) { setError(errs[0] ?? "Write a short message."); return; }
    setBusy(true); setError(null);
    try {
      const { run_id } = await api.upload(msg.trim(), files);
      router.push(`/run/${run_id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="rounded-xl border border-rule bg-card p-4" aria-label="Upload your own documents" data-testid="upload-box">
      <h3 className="text-lg font-semibold">Upload your own documents</h3>
      <p className="mt-1 text-[15px] text-mute">
        Up to 3 PNG, JPEG or PDF files (3 MB each, PDFs up to 3 pages). Use <b>synthetic documents only</b>: do not upload real personal or
        financial documents. Name a demo policy such as HI-1001 (health) or PC-2002 (motor) on the document.
      </p>
      <label className="mt-3 block text-sm font-semibold">Documents
        <input type="file" multiple accept={ACCEPT} disabled={replay} onChange={(e) => setFiles(Array.from(e.target.files ?? []))}
          className="mt-1 block w-full text-[14px]" />
      </label>
      <label className="mt-3 block text-sm font-semibold">Message
        <textarea value={msg} onChange={(e) => setMsg(e.target.value)} rows={2} maxLength={500} disabled={replay}
          className="mt-1 w-full rounded-lg border border-rule bg-background px-3 py-2 text-[15px] font-normal" />
      </label>
      {problems.length > 0 && <ul role="alert" className="mt-2 list-disc pl-5 text-sm text-red">{problems.map((p) => <li key={p}>{p}</li>)}</ul>}
      {replay && <p className="mt-2 text-sm text-mute">Uploads need Live mode. Switch off Replay above to use them.</p>}
      <button type="submit" disabled={busy || replay || files.length === 0 || problems.length > 0}
        className="mt-3 min-h-11 rounded-[10px] bg-acc px-4 text-sm font-semibold text-white disabled:opacity-50">{busy ? "Uploading…" : "Start run"}</button>
      {error && <p role="alert" className="mt-2 text-sm text-red">Could not start the run: {error}</p>}
    </form>
  );
}
