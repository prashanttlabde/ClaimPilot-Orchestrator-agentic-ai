# ClaimPilot — Architecture

> **Independent student project.** Not affiliated with, endorsed by, or built for any insurer. All policies, customers, claims and documents are synthetic.

ClaimPilot is a multi-agent workflow for general-insurance operations. It reads claim documents, checks claims against policy wording, answers customer questions, and drafts customer messages. A claims officer makes the final call at one human-in-the-loop step. The whole run is shown as a clickable, n8n-style canvas.

---

## 1. Goals and constraints

| Goal | How the design meets it |
|---|---|
| Does real work end to end | Four flows: document reading, claim check, customer support, and the settlement or query letter |
| Agentic | A boss agent plans the route. Sub-agents call tools (SQL, retrieval, rules engine) through Groq tool calling |
| Human in the loop | One mandatory decision node: **Claims Officer Review**. Overrides need a reason, and the reason is stored |
| Runs on free Groq keys | Each agent is pinned to the model whose free quota and strengths fit its job. A rate-limit-aware router tracks the quota |
| Serverless-safe on Vercel | The run executes **one node per HTTP request**, so no request runs long and the UI animates node by node |
| Governance | PII masking before any LLM call, a prompt-injection guard on document text, schema-validated outputs, an audit log, and an eval harness |
| Cost-conscious | Text is extracted from PDFs for free before any vision call. Rules are deterministic Python. Retrieval uses Postgres full-text search, so no embedding API is needed |

---

## 2. System view

```
┌──────────────────────────── Vercel (one project) ─────────────────────────────┐
│                                                                                │
│  Next.js 15 (App Router, TS, Tailwind, shadcn/ui, React Flow)                  │
│   /                 landing + scenario picker                                  │
│   /run/[id]         n8n-style canvas, node inspector, live token meters         │
│   /review           claims officer inbox (HITL)                                │
│   /observability    tokens, latency, cost, override rate, eval scores          │
│        │  fetch /api/py/*                                                      │
│        ▼                                                                       │
│  FastAPI on Vercel Python runtime (api/index.py)                               │
│   ├─ graph/        workflow definition + step executor (state machine)         │
│   ├─ agents/       boss, triage, doc_reader, policy_rag, claim_checker, comms  │
│   ├─ tools/        sql tools, clause search, rules engine, pii masker, guard   │
│   ├─ llm/          Groq client + ModelRouter (quota buckets, fallback, retry)  │
│   └─ evals/        golden cases + scorer                                       │
│        │                                   │                                   │
└────────┼───────────────────────────────────┼───────────────────────────────────┘
         ▼                                   ▼
   Neon Postgres (pooled)               Groq API (free tier)
   policies, clauses (tsvector),        gpt-oss-120b · gpt-oss-20b ·
   claims, runs, run_steps, decisions,  qwen3.8-27b (vision) ·
   documents, model_usage, evals        prompt-guard-2-86m · gpt-oss-safeguard-20b
```

**Why FastAPI inside the Next.js project?** The JD asks for Python. Vercel runs `api/*.py` as Python functions beside Next.js (the official Next.js + FastAPI starter pattern), so you keep one repo and one deploy.

---

## 3. Orchestration pattern: boss agent and sub-agents

```
                         ┌───────────────────────┐
   Trigger (upload /     │  BOSS · Orchestrator  │  gpt-oss-120b
   chat / email) ───────▶│  plan route, then     │  2 calls per run
                         │  synthesise verdict   │
                         └──────────┬────────────┘
                                    │ plan = ordered list of allowed nodes
        ┌──────────────┬────────────┼─────────────┬──────────────┬─────────────┐
        ▼              ▼            ▼             ▼              ▼             ▼
   Guard (no LLM    Triage      Doc Reader    Policy RAG    Claim Checker    Comms
   + prompt-guard)  gpt-oss-20b qwen3.8-27b   gpt-oss-20b   rules + qwen3.8  gpt-oss-20b
   PII mask,        intent,     OCR → JSON    clause search  eligibility,    letter / reply
   injection score  urgency,    fields        + cited answer fraud flags     + safeguard check
                    line of biz
                                    │
                                    ▼
                    ┌──────────────────────────────┐
                    │ HUMAN · Claims Officer Review │  approve / reject / request info
                    └──────────────────────────────┘
                                    │
                                    ▼
                         Comms → Audit log → Done
```

**Rules of the pattern**

1. The boss **plans but never acts**. It returns a JSON plan that names nodes from a fixed allow-list. The executor validates the plan, and an unknown node is rejected and replaced with the default route for that intent.
2. Each sub-agent gets **only the state slice it needs** (for example, the RAG agent never sees raw document images). This keeps tokens low and limits what a prompt injection could reach.
3. Each sub-agent returns a **Pydantic-validated object**. On a schema failure it retries once with the validation error appended, then marks the node `needs_human`.
4. **Deterministic first, LLM second.** Sum-insured limits, policy dates, waiting periods, duplicate claims and bill-total arithmetic are Python. The LLM explains, extracts and drafts.
5. The **HITL node blocks the graph.** Nothing customer-facing that changes money goes out before a human decision.

### Routing by intent

| Intent from triage | Route |
|---|---|
| `claim_submission` | guard → triage → doc_reader → policy_rag → claim_checker → boss.synthesise → **HUMAN** → comms → audit |
| `support_query` | guard → triage → policy_rag → boss.synthesise → (confidence < 0.7 or complaint → **HUMAN**) → comms → audit |
| `document_only` | guard → triage → doc_reader → comms (receipt) → audit |
| guard verdict `unsafe` | quarantine → **HUMAN** → audit (no other LLM calls) |

---

## 4. Model allocation (Groq free tier)

Verified against Groq's docs on 16 Dec 2026. `llama-3.1-8b-instant`, `llama-3.3-70b-versatile`, Llama 4 Scout and Llama Guard 4 have all been **shut down**. Don't use them, even though older tutorials still do.

| Agent | Model | Why this model | Calls / run | Token budget per call (in / out) |
|---|---|---|---|---|
| Boss: plan | `openai/gpt-oss-120b` | Strongest reasoning, reliable JSON | 1 | 1,200 / 300 |
| Boss: synthesise | `openai/gpt-oss-120b` | Weighs evidence from all sub-agents | 1 | 3,000 / 600 |
| Guard | `meta-llama/llama-prompt-guard-2-86m` | Tiny classifier, separate quota, 512-token window | 1–3 (one per 512-token chunk; sample at most 3) | 512 / – |
| Triage | `openai/gpt-oss-20b` | Fastest model, cheap classification | 1 | 800 / 200 |
| Doc Reader | `qwen/qwen3.8-27b` | The only current Groq vision model. Each image ≈ 2,048 input tokens | 1 per ≤2 images | 5,000 / 800 |
| Policy RAG | `openai/gpt-oss-20b` | Grounded answers from retrieved clauses | 1 (+1 tool round) | 3,000 / 500 |
| Claim Checker | `qwen/qwen3.8-27b` (text, low reasoning effort) | Spreads load away from 20b. Good at structured reasoning | 1 | 2,500 / 500 |
| Comms | `openai/gpt-oss-20b` | Short drafting | 1 | 1,500 / 400 |
| Outbound compliance check (optional) | `openai/gpt-oss-safeguard-20b` | Checks the outbound message against a written policy (no payout promise before approval, no PII) | 1 | 1,500 / 100 |

**About 8 LLM calls per claim run, spread over 5 separate quota pools.** No single model gets more than 3 calls.

### Free-tier limits and how the router handles them

Groq applies limits per model at organisation level, on four dimensions: **RPM, RPD, TPM, TPD**. Whichever runs out first binds. Published examples for the free plan are around **30 RPM / 8K TPM / 200K TPD** for the gpt-oss and Qwen models, with RPD reported at 1K, and one third-party source says it fell to 100 on 14 Dec 2026. **Treat the numbers as config, not constants.** Check `console.groq.com/settings/limits` for your own account, and let the router learn from response headers.

`ModelRouter` (in `api/llm/router.py`):

- Keeps a per-model token bucket (RPM and TPM) in memory, plus daily counters (RPD and TPD) in the Neon table `model_usage`.
- Reads Groq's `x-ratelimit-remaining-requests`, `x-ratelimit-remaining-tokens` and `retry-after` headers after every call, and corrects its counters from them.
- Before a call, it estimates tokens (`len(text)/4` + 2,048 per image + max_tokens). If the call would break TPM, it **waits** when the wait is under 8 s. Otherwise it **falls back** along the chain:
  - `gpt-oss-120b → qwen3.8-27b → gpt-oss-20b`
  - `gpt-oss-20b → qwen3.8-27b → gpt-oss-120b`
  - `qwen3.8-27b (vision) → no fallback → node = needs_human`, with the message "Document needs manual reading"
- On HTTP 429 it retries once after `retry-after`, then falls back.
- If daily quota is exhausted, it switches the UI to **Replay mode**: recorded runs are stored in `runs` with `is_recording=true` and replayed with the same timings. **Your live demo can't die from a 429.**

Daily capacity: at 100 RPD per model the bottleneck is gpt-oss-20b at 3 calls per run, so about **30 claim runs a day**. At 1K RPD it's about 300. That's enough for a demo and the eval suite.

---

## 5. Step execution model (serverless-safe)

```
POST /api/py/runs                  → create run, store inputs, return run_id + workflow graph
POST /api/py/runs/{id}/step        → execute exactly one node, persist output, return node result
                                     (UI calls this in a loop and animates each node)
GET  /api/py/runs/{id}             → full state for reload / share
POST /api/py/runs/{id}/decision    → human decision {action, note, overrides}, resumes graph
POST /api/py/runs/{id}/replay      → replay a recorded run (demo safety)
```

Each `/step` request loads `runs.state` (JSONB), runs the next node, writes `run_steps` and the new state, and returns. A step takes 0.3–4 s. No request holds a long connection, so it stays well inside Vercel function limits, and a browser refresh resumes exactly where it was.

Run status machine: `created → running → awaiting_human → running → completed | failed | quarantined`.

---

## 6. Data model (Neon Postgres)

```sql
policies(id, policy_no, product, holder_name, sum_insured, start_date, end_date,
         waiting_period_days, deductible, status, customer_id)
policy_clauses(id, product, clause_no, title, body, tsv tsvector)   -- GIN index on tsv
customers(id, name, email_masked, phone_masked, city)
claims(id, claim_no, policy_id, type, incident_date, amount_claimed, status, created_at)
documents(id, run_id, filename, mime, bytes bytea, sha256, pages int, text_extracted text)
runs(id, scenario, intent, status, state jsonb, plan jsonb, is_recording bool,
     total_tokens int, total_cost_usd numeric, created_at, completed_at)
run_steps(id, run_id, node_id, agent, model, status, input jsonb, output jsonb,
          prompt_tokens, completion_tokens, latency_ms, cost_usd, fallback_used bool,
          error text, started_at)
decisions(id, run_id, officer, ai_recommendation, action, note, overridden bool, created_at)
model_usage(model, day date, requests int, tokens int, primary key(model, day))
eval_cases(id, name, scenario, input jsonb, expected jsonb)
eval_results(id, eval_run_id, case_id, passed bool, scores jsonb, tokens int, latency_ms int)
```

Retrieval uses `websearch_to_tsquery('english', q)` ranked by `ts_rank_cd`, filtered by `product`, top 5. If you have spare time, pgvector embeddings are a drop-in upgrade, but they aren't needed for the demo.

---

## 7. Security and governance

| Risk | Control |
|---|---|
| PII sent to the LLM | `pii.mask()` regex for PAN, Aadhaar-like 12-digit, phone, email, bank account. Tokens like `<PAN_1>` are unmasked only in the final letter, server-side |
| Prompt injection in a document | Prompt Guard 2 scores the extracted text. Above 0.8 → `quarantined`. Document text always goes inside `<document>` tags with an instruction to treat it as data |
| Hallucinated policy terms | RAG answers must cite `clause_no`. The validator rejects a citation that isn't in the retrieved set |
| Model approves a payout on its own | Impossible by design. No tool can change claim status; only `/decision` (the human) can |
| Unsafe outbound message | Optional safeguard model check + rule: never state an amount as "approved" unless decision = approve |
| Key leakage | `GROQ_API_KEY` and `DATABASE_URL` live only in Vercel env vars, server-side. None start with `NEXT_PUBLIC_` |
| Abuse of the public demo | Per-IP limit of 10 runs/hour (Neon counter). Upload cap 3 MB, max 3 pages |
| Accountability | `run_steps` stores every prompt version, model, token count, cost and output. `decisions` stores who overrode what and why |

---

## 8. Evaluation and observability

- **Golden set** of 12 synthetic cases (approve, reject, need-info, injection, support query). `python -m api.evals.run` scores:
  - field extraction exact-match (claimant, dates, amounts, diagnosis or damage)
  - decision agreement with the expected recommendation
  - citation validity
  - injection catch rate
  - tokens, latency and shadow cost per run
- **Shadow cost** = tokens × Groq's published paid price per model, from a config table. It shows what the run would cost in production, even though the free tier charges nothing.
- **/observability** charts: runs per day, tokens per model against the daily cap, p50/p95 latency per node, fallback rate, human override rate, and eval pass rate over time.

---

## 9. Mapping to the JD

| JD skill or duty | Where it shows |
|---|---|
| Build agents that plan, use tools and APIs, end to end | Boss plans; sub-agents use SQL, search and rules tools; demo runs upload → letter |
| Claims, underwriting, service workflows with human review | Claim and support flows, Claims Officer Review node |
| RAG, OCR, data extraction | Policy RAG over clauses; vision OCR; Pydantic extraction schemas |
| Test for accuracy, cost, security, governance | Eval harness, shadow cost, guard + PII masking, audit tables |
| Present demos to leadership | Clickable canvas + replay mode + observability page |
| Document architecture and test results | This file, IMPLEMENTATION.md, eval report in README |
| Monitoring dashboards for performance and cost | /observability |
| Python, SQL, REST APIs, cloud | FastAPI, Neon SQL, REST endpoints, Vercel |
