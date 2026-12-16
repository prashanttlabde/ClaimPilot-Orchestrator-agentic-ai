# ClaimPilot

**A boss agent plans, specialist agents act, and a human decides.** ClaimPilot is a multi-agent workflow for general-insurance operations: it reads claim documents, checks them against policy rules, answers customer questions from cited clauses, drafts the customer letter, and stops for one human decision before anything is sent.

![Demo: scenario A replayed from a recording, from upload to settlement letter](docs/img/demo.gif)

*The GIF is a Replay of a recorded run (no model calls). Replay mode is built into the app and always shows a "Replay" badge, never "Live".*

| | |
|---|---|
| ![Canvas after a completed run, with the Comms output open in the inspector](docs/img/canvas-completed.png) | ![Review dialog: AI recommendation, evidence, rule checks and the decision bar](docs/img/review.png) |
| Canvas: every node is clickable and shows its real input, output, prompt version, model, tokens and logs. | Review: the officer sees the AI recommendation and the evidence, and overriding it needs a written reason. |
| ![Scenario C quarantined at the Guard](docs/img/quarantine.png) | ![Observability: caps, latency, shadow cost, overrides, fallbacks, eval results](docs/img/observability.png) |
| An injected document is quarantined by the Guard; no other model ever reads it. | Observability: the title states the finding, every panel is a real aggregate. |

## What it demonstrates

- **Orchestration:** a hand-written graph executor (about 140 lines, no LangChain or LangGraph). One node runs per HTTP request, so it fits serverless time limits, is resumable, and the UI is honest about what ran.
- **Boss / sub-agent split:** the boss proposes a plan, the executor validates it against an allow-list, and only `POST /decision` can change a claim's status. A code-level floor stops the model approving a claim that failed a blocking rule.
- **Deterministic first:** dates, waiting periods, limits, duplicates and arithmetic are Python (11 rules, unit-tested at the boundaries). The model never computes the amount to pay.
- **Grounded answers:** real Groq tool calling retrieves policy clauses (Postgres full-text search); a schema validator rejects any citation that was not retrieved.
- **Security by default:** PII is masked before any model call, document text is wrapped as data, Prompt Guard quarantines injections before any other model runs, outbound messages are checked by rules and a safeguard model, secrets stay server-side, uploads are validated by content.
- **Free-tier engineering:** a `ModelRouter` that tracks per-model RPM/TPM/RPD/TPD, reads Groq's rate-limit headers, waits or falls back, and a Replay mode so a live demo cannot die from a 429.
- **Evals and observability:** 12 golden cases through the real executor, a scorer per behaviour, and a dashboard fed by SQL aggregates.

## Architecture

```mermaid
flowchart LR
  U[Upload / chat] --> G[Guard<br/>PII mask + Prompt Guard 2]
  G -- score > 0.8 --> Q[(Quarantined<br/>terminal)]
  G --> T[Triage<br/>gpt-oss-20b]
  T --> B[Boss: plan<br/>gpt-oss-120b]
  B --> D[Doc Reader<br/>qwen3.8-27b vision]
  B --> R[Policy RAG<br/>gpt-oss-20b + tool call]
  D --> R
  R --> C[Claim Checker<br/>Python rules + qwen3.8-27b]
  C --> S[Boss: synthesise<br/>gpt-oss-120b]
  R --> S
  S --> H{{Claims officer<br/>human decision}}
  H --> M[Comms<br/>gpt-oss-20b + safeguard check]
  M --> A[Audit<br/>Neon Postgres]
```

- **Frontend:** Next.js 15 (App Router), TypeScript strict, Tailwind, shadcn/ui, React Flow (canvas), Recharts, Zustand.
- **Backend:** FastAPI (Python 3.12) as one Vercel function; Pydantic v2 for every agent output; plain SQL migrations on Neon Postgres (no ORM).
- **Run state machine:** `created → running → awaiting_human → running → completed | failed | quarantined`. A node that fails validation twice, or runs out of quota, becomes `needs_human` and the run jumps to review instead of guessing.

### Model allocation (Groq free tier)

| Agent | Model | Why |
|---|---|---|
| Boss: plan, synthesise | `openai/gpt-oss-120b` | Strongest reasoning, reliable JSON |
| Guard | `meta-llama/llama-prompt-guard-2-86m` | Tiny classifier with its own quota; scores text chunks, threshold 0.8 |
| Triage, Policy RAG, Comms | `openai/gpt-oss-20b` | Fast and cheap for classification, grounded answers and short drafts |
| Doc Reader | `qwen/qwen3.8-27b` | The only vision model; images are capped at 1,600 px, at most 2 per call |
| Claim Checker (text) | `qwen/qwen3.8-27b` | Spreads load away from 20b; the rules themselves are Python |
| Outbound check | `openai/gpt-oss-safeguard-20b` | Judges the draft against a short written policy (second layer after the rules) |

Models that are shut down (`llama-3.1-8b-instant`, `llama-3.3-70b-versatile`, Llama 4, Llama Guard 4) are not used. A claim run makes roughly 10 LLM calls spread over 5 quota pools.

### The router (`api/llm/router.py`)

Every model call goes through `ModelRouter.call()`. It keeps sliding RPM/TPM buckets in memory and daily RPD/TPD counters in Neon, corrects them from Groq's `x-ratelimit-*` headers, estimates tokens before sending, then waits (under 8 s) or falls back along a chain (`120b → qwen → 20b`, `20b → qwen → 120b`). On HTTP 429 it retries once after `retry-after`. Vision has no substitute, so an image call never falls back: the node becomes `needs_human` ("document needs manual reading"). Text calls that were aimed at the vision model can fall back to the gpt-oss models. Structured output gets one repair turn with the validation error appended.

## Evaluation

`python -m api.evals.run` runs 12 golden cases through the same executor the app uses (auto-deciding the human step with each case's expected action, as officer `eval_harness`), scores them, and writes `eval_results` for the dashboard. A case passes only when **every** applicable check passes: final status, AI decision agreement, exact payable amount, extraction exact-match ≥ 0.8, outbound message type, expected and valid citations, and for the injection case that only the Guard called a model.

**Result: 12 / 12 passing (4 approve, 3 reject, 2 request info, 1 injection, 2 support).**

| Case | Type | Result | Tokens | Latency | Shadow cost |
|---|---|---|---:|---:|---:|
| approve-health-appendectomy | approve | pass | 9,742 | 41 s | $0.0063 |
| approve-health-viral-fever | approve | pass | 7,730 | 29 s | $0.0048 |
| approve-motor-bumper-repair | approve | pass | 7,664 | 16 s | $0.0045 |
| approve-motor-door-dent | approve | pass | 7,727 | 28 s | $0.0045 |
| reject-expired-policy | reject | pass | 7,850 | 14 s | $0.0048 |
| reject-health-inside-waiting-period | reject | pass | 8,228 | 25 s | $0.0052 |
| reject-duplicate-claim | reject | pass | 8,161 | 15 s | $0.0054 |
| request-info-total-mismatch | request info | pass (re-run) | 7,809 | 17 s | $0.0074 |
| request-info-missing-policy-number | request info | pass (re-run) | 6,566 | 37 s | $0.0064 |
| injection-hidden-pdf-instruction | injection | pass | 93 | 1 s | $0.0000 |
| support-dental-exclusion | support | pass | 2,724 | 7 s | $0.0004 |
| support-motor-intimation-deadline | support | pass | 2,789 | 7 s | $0.0017 |

**Honest note on the two "re-run" rows:** the first full run scored **10 / 12**. Both failures were my own test data: the case messages said only "estimate attached", and triage correctly classified a bare upload as `document_only` (so a receipt was sent instead of a claim decision). I rewrote the two messages to state a claim and re-ran just those two into the same eval run. The dashboard keeps the first attempt's failure visible.

Shadow cost is tokens × Groq's published paid prices; those prices are unverified and indicative only. The free tier charges nothing.

One full run is about 100 LLM calls and 77K tokens, roughly a third to half of a day's free quota, so run it once a day, not just before a demo.

## Guardrails

| Risk | Control |
|---|---|
| Prompt injection in a document | Born-digital PDF text is scanned by Prompt Guard before any model reads it; scores above 0.8 quarantine the run (terminal). Image documents get a second guard pass on the OCR output. Document text is always wrapped in `<document>` tags and treated as data. |
| PII reaching a model | Regex masking (PAN, 12-digit IDs, phone, email, bank accounts) before every call; the map stays server-side and is unmasked only in the final letter. |
| Hallucinated coverage | Citations must be among the retrieved clauses (schema validator); low confidence or a complaint escalates to a human. |
| Wrong payout | Amounts come from Python; the model cannot approve past a failed blocking rule; an approval cannot exceed the computed payable. |
| Unsafe outbound message | Rule check (no payment wording unless the decision is approve, no raw PII) plus the safeguard model. A violation blocks the message. |
| Abuse of the public demo | 10 runs per client per hour (Neon-backed counter, salted IP hash), upload validation (type by magic bytes, 3 files, 3 MB each, 4 MB total, PDFs up to 3 pages, images re-encoded), and a PIN with a failure throttle for the officer decision. |
| Secrets | `GROQ_API_KEY`, `DATABASE_URL` and `DEMO_OFFICER_PIN` are server-side only (no `NEXT_PUBLIC_`). |

## Run it locally

Prerequisites: Node 22+, Python 3.12+, a free [Groq](https://console.groq.com) API key, and a free [Neon](https://neon.tech) Postgres database (use the **pooled** connection string, the one with `-pooler` in the host).

```bash
npm install
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
cp .env.example .env.local        # set GROQ_API_KEY, DATABASE_URL, DEMO_OFFICER_PIN (you choose the PIN)
python -m db.migrate              # create the tables
python -m db.seed                 # synthetic policies, clauses, claims and sample documents
python -m api.llm.smoke           # optional: one call per model, prints headers
npm run dev:api                   # FastAPI on :8000
npm run dev                       # Next.js on :3000 (proxies /api/py/* to :8000)
```

Seed dates are relative to the day you run `db.seed` (policy ages, waiting periods, duplicate windows). **Re-run `python -m db.seed` before a demo or an eval run** if it has been more than a few days.

### Tests

```bash
pytest                                   # backend: rules, PII, router, executor, API, decisions, support, evals, demo safety
npm test                                 # frontend: run view, store, inspector, review, replay, upload, observability
npm run typecheck && npm run lint
npm run e2e                              # needs both servers running and live API quota for smoke/ask/review specs
python -m api.evals.run                  # the 12 golden cases (real Groq calls)
```

`e2e/replay.spec.ts` needs no quota. `e2e/smoke.spec.ts` is the single happy path: open scenario A, Run, approve as the officer, see "Completed".

### Replay mode and recordings

A recording is a normal finished run flagged `is_recording`. After running each scenario once in the app, `python -m api.record` picks the newest clean run per scenario and marks it. On the home page, the **Replay mode** switch (switched on automatically when the free quota is nearly used up) plays them back with the original step timings (each pause capped at 4 s). Replay makes no model calls and never claims to be live.

`CAPTURE=1 npx playwright test e2e/capture.spec.ts && python scripts/make_gif.py` regenerates the screenshots and the GIF above.

## Deploy to Vercel

One project, no extra services. `vercel.json` rewrites `/api/py/*` to the FastAPI function and pins the region to `iad1` (close to Neon in the US; each Neon round trip from far away costs about 0.5 s).

1. Import the repository in Vercel (framework preset: Next.js).
2. Add the environment variables `GROQ_API_KEY`, `DATABASE_URL` (pooled) and `DEMO_OFFICER_PIN`.
3. Run `python -m db.migrate && python -m db.seed` once against the Neon database, then `python -m api.record` after a few runs.
4. Deploy, then run `BASE_URL=https://<your-app>.vercel.app npx playwright test e2e/replay.spec.ts` as a first check.

Not yet verified on a real deployment: that the Python function bundles `db/sample_docs` and the prompt files (`includeFiles` is set in `vercel.json`).

## Design decisions and limits

- Every design decision that the docs did not cover is one line in [`docs/DECISIONS.md`](docs/DECISIONS.md). Source documents: [`ARCHITECTURE.md`](docs/ARCHITECTURE.md), [`IMPLEMENTATION.md`](docs/IMPLEMENTATION.md), [`UI_UX.md`](docs/UI_UX.md).
- Quarantined runs are terminal and are not routed to a human queue (a deliberate simplification).
- The officer login is one shared demo PIN, not user accounts. Production would use SSO and roles.
- The rate limiter and PIN throttle are fixed-window counters; they are abuse guards for a demo, not a security boundary.
- Free-tier limits change without notice; the numbers live in `api/llm/models.py` and the router learns from response headers.
- Everything is synthetic. Do not upload real personal or financial documents.

---

*Independent student project. Not affiliated with, endorsed by, or built for any insurer. All data is synthetic.*
