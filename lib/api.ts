/** Thin typed client for /api/py/*. Errors keep the server's message so the UI can show the real cause. */
import type { Observability } from "./observability";
import type { Recording } from "./mode";
import type { DecisionAction, DecisionResponse, ReviewItem, RunResponse, StepResult } from "./types";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api/py${path}`, { ...init, headers: { "content-type": "application/json", ...init?.headers } });
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail ?? detail; } catch { /* non-JSON error body */ }
    throw new ApiError(res.status, typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return res.json() as Promise<T>;
}

export const api = {
  createRun: (scenario: string, message?: string) =>
    call<{ run_id: string; status: string; plan: string[] }>("/runs", { method: "POST", body: JSON.stringify({ scenario, message }) }),
  step: (runId: string) => call<StepResult>(`/runs/${runId}/step`, { method: "POST" }),
  getRun: (runId: string) => call<RunResponse>(`/runs/${runId}`),
  decide: (runId: string, body: { action: DecisionAction; note?: string; payable_amount?: number | null; pin: string }) =>
    call<DecisionResponse>(`/runs/${runId}/decision`, { method: "POST", body: JSON.stringify(body) }),
  recordings: () => call<{ live_available: boolean; recordings: Recording[] }>("/recordings"),
  /** Multipart upload: the browser sets the content-type (with the boundary), so this bypasses `call`'s JSON header. */
  upload: async (message: string, files: File[]) => {
    const fd = new FormData();
    fd.append("message", message);
    files.forEach((f) => fd.append("files", f));
    const res = await fetch("/api/py/runs/upload", { method: "POST", body: fd });
    if (!res.ok) {
      let detail = res.statusText;
      try { detail = (await res.json()).detail ?? detail; } catch { /* non-JSON body */ }
      throw new ApiError(res.status, typeof detail === "string" ? detail : JSON.stringify(detail));
    }
    return (await res.json()) as { run_id: string; status: string; plan: string[] };
  },
  observability: () => call<Observability>("/observability"),
  listReview: () => call<{ items: ReviewItem[] }>("/review"),
  docUrl: (runId: string, docId: string) => `/api/py/runs/${runId}/documents/${docId}`,
  sampleUrl: (filename: string) => `/api/py/samples/${filename}`,
};
