# ClaimPilot — UI/UX Design

The app has two audiences in one room: **business leaders**, who want to see work get done and who stays in control, and **engineers**, who want to see prompts, tokens, models and failure handling. The canvas serves both. Leaders read the flow; engineers click into the nodes.

Clickable reference: `design/prototype.html`. Build the real app to match it.

---

## 1. Design principles

1. **The workflow is the product.** The canvas fills about 70% of the screen. Everything else is a drawer or a panel.
2. **Show, don't claim.** Every node exposes its real input, output, model, tokens, latency and cost. Nothing is hidden behind "AI magic".
3. **The human is visually different.** The review node is larger, uses the accent colour, and is the only node with a person icon. Execution visibly pauses there.
4. **Calm by default.** Status is colour plus icon plus text (never colour alone). Motion is short (≤300 ms) and switched off under reduced motion.
5. **Demo-safe.** Every screen works in Replay mode and says so with a badge.

---

## 2. Screens

| Route | Purpose | Primary action |
|---|---|---|
| `/` | Pitch line, 4 scenario cards, "Ask about your policy" chat box, disclaimer | Start a scenario |
| `/run/[id]` | n8n-style canvas + node inspector + run header | Run / Step / Replay |
| `/review` | Claims officer inbox (runs awaiting a human) | Approve / Reject / Request info |
| `/observability` | Tokens vs. caps, latency, shadow cost, override rate, eval pass rate | Filter by day or model |
| `/architecture` | Static diagram + model table (for the interview) | — |

### Scenario cards on `/`
| Card | Input | Expected path |
|---|---|---|
| A · Clean health claim | hospital bill + discharge summary | approve → human approves → settlement letter |
| B · Motor claim with mismatch | repair estimate (total ≠ items) on a 20-day-old policy | 2 flags → request info |
| C · Suspicious document | bill containing injected instructions | quarantined at Guard → human |
| D · Customer question | "Is cataract surgery covered in my first year?" | RAG answer with clause citation |

Each card shows: title, one-line description, the docs it uses (thumbnails), and "≈ 8 LLM calls · 5 models".

---

## 3. Canvas (`/run/[id]`)

### Layout
```
┌────────────────────────────────────────────────────────────────────────────┐
│ ClaimPilot ▸ Run #A-1042  ● Running   [▶ Run] [⏭ Step] [↺ Reset] [Replay ◻] │
│ Tokens: 120b ▓▓░░ 3.1k/8k TPM · 20b ▓░░ · qwen ▓▓▓░ · guard ░   Cost $0.0011 │
├──────────────────────────────────────────────────────┬─────────────────────┤
│                                                      │  NODE INSPECTOR      │
│   [Trigger]──▶[Guard]──▶[Triage]──▶[BOSS]            │  Doc Reader ✓ 2.1 s  │
│                                     │                │  Input|Output|Prompt │
│               ┌────────────┬────────┼────────┐       │  |Model|Logs         │
│               ▼            ▼        ▼        │       │  { json … }          │
│          [Doc Reader] [Policy RAG] [Checker] │       │                      │
│               └────────────┴────┬───┘        │       │                      │
│                                 ▼            │       │                      │
│                          [BOSS · Synth]      │       │                      │
│                                 ▼            │       │                      │
│                       [👤 Claims Officer]     │       │                      │
│                                 ▼            │       │                      │
│                          [Comms]──▶[Audit]   │       │                      │
├──────────────────────────────────────────────────────┴─────────────────────┤
│ Timeline: guard 0.4s · triage 0.6s · plan 1.1s · reader 2.1s · rag 1.4s …   │
└────────────────────────────────────────────────────────────────────────────┘
```
On screens under 900 px the inspector becomes a bottom sheet and the canvas fits to view.

### Node anatomy (custom React Flow node)
```
┌──────────────────────────────┐
│ ◉ icon  Doc Reader       ✓   │  ← status chip
│ qwen3.8-27b · vision         │  ← model (mono, small)
│ 2 fields low-confidence      │  ← one-line result summary
│ 1.2k tok · 2.1 s             │
└──────────────────────────────┘
```
Node types: **Trigger**, **Guard** (shield), **Agent** (sub-agent), **Boss** (larger, crown or route icon), **Router** (diamond, for intent branching), **Human** (person, accent border, larger), **Output** (comms, audit).

### Node states
| State | Visual | When |
|---|---|---|
| idle | grey outline | not yet reached |
| queued | dashed outline | in plan, next up |
| running | accent outline + pulsing dot, edge into it animates | request in flight |
| done | solid ink outline + ✓ | output validated |
| fallback | done + small "↪ fallback" tag | router used the backup model |
| needs_human | amber outline + ! | schema failed twice or vision unavailable |
| blocked | accent fill, "Waiting for officer" | HITL pause |
| quarantined | red outline + shield-x | guard unsafe |
| skipped | faded, strikethrough label | not in the boss's plan |

Edges: grey by default. The edge that carried data animates once (dash flow) and then stays solid ink. Edges not in the plan are faded.

### Inspector tabs
- **Input**: the state slice the agent received (PII masked, shown as `<PAN_1>`)
- **Output**: the validated JSON, with a pretty/raw toggle and Copy
- **Prompt**: rendered system + user prompt, prompt version
- **Model**: model used, fallback chain, tokens in/out, latency, shadow cost, rate-limit headroom after the call
- **Logs**: retries, validation errors, guard score

---

## 4. Interaction details
- **Run** steps through nodes automatically with 350 ms pacing. **Step** runs exactly one node, which is the best mode for explaining things in an interview.
- Clicking a node while running doesn't pause the run; the inspector live-updates if that node is the active one.
- Space = Run/Pause, → = Step, Esc = close inspector, F = fit view.
- At the HITL node, the canvas shows a banner: "Waiting for claims officer → Open review". In the demo, the review panel can open as a modal over the canvas so you never leave the screen.

---

## 5. Human review (`/review` and modal)

```
┌───────────────────────────── Claim CLM-2026-0142 · Health ─────────────────┐
│ AI recommendation:  APPROVE ₹48,250   confidence 0.86                       │
│ Why (4 reasons a human can verify)                                          │
│  ✓ Policy active on admission date (01 Dec)       [clause 2.1]              │
│  ✓ Bill items sum to printed total ₹53,250                                  │
│  ✓ Diagnosis not in exclusions                     [clause 4.3]             │
│  ! Room rent exceeds 1% sub-limit: ₹5,000 deducted [clause 3.2]             │
├───────────────────────────────┬─────────────────────────────────────────────┤
│ Evidence                      │ Rule checks (7)                             │
│ [bill.png] [discharge.png]    │ ✓ active  ✓ waiting  ✓ SI  ✓ totals ...     │
│ Extracted fields + confidence │ Risk score 0.12 · Red flags: none           │
├───────────────────────────────┴─────────────────────────────────────────────┤
│ Payable amount [ 48,250 ]   Note (required if you disagree) [_________]     │
│ [ Approve ]   [ Request info ]   [ Reject ]                                  │
└─────────────────────────────────────────────────────────────────────────────┘
```
- The three buttons are equal in size, so the UI doesn't nudge the officer toward the AI's choice.
- If the selected action differs from the AI's, the note field turns required, with the label "Override reason".
- After submitting: a toast says "Decision recorded · audit #…" and the canvas resumes.

---

## 6. Observability (`/observability`)
1. **Title with the finding**, e.g. "8.1 LLM calls per claim; no model above 40% of its daily cap"
2. Daily cap meters per model: requests and tokens used vs. limit
3. Latency per node (p50 / p95 bars)
4. Shadow cost per run (line) + average tokens per run
5. Human override rate and the top override reasons
6. Eval pass rate by case type (table) + last eval run time
7. Fallback events (count, which model replaced which)

---

## 7. Visual system
- **Type:** Inter for UI; Libre Caslon Text for page titles only; JetBrains Mono for model names and JSON.
- **Colour:** white ground, ink `#14161a`, deep teal `#0b5d63` as the single accent (running, human node, primary buttons), amber `#b26a00` for needs-human, red `#b3261e` for quarantine/reject, grey `#d5d9de` rules. Dark theme: ground `#0d1416`, ink `#e7eceb`, teal lifted to `#4fb3b0`.
- **Canvas:** 20 px dot grid in a light rule grey; nodes 220 px wide, 10 px radius, 1.5 px borders, no shadows except while dragging.
- **Icons:** lucide-react (Shield, Filter, Crown/Route, FileScan, BookOpen, ListChecks, User, Mail, ScrollText).
- **No insurer branding**, no logos; footer disclaimer on every page.

---

## 8. Three-minute demo script (for the interview)

| Time | Do | Say |
|---|---|---|
| 0:00 | Open `/` | "ClaimPilot is a student project: a boss agent orchestrates five sub-agents for document reading, policy Q&A, claim checks and customer comms, with one human decision. All data is synthetic." |
| 0:20 | Scenario A → **Step** through Guard, Triage, Boss | "Guard masks PII and scores injection risk. Triage on gpt-oss-20b classifies. The boss on gpt-oss-120b only plans; it can't act." |
| 0:50 | Click Doc Reader → Output tab | "Vision OCR on Qwen 3.8 into a validated schema. Text PDFs skip vision entirely, which saves tokens." |
| 1:10 | Click Checker → Logs | "Arithmetic and dates are deterministic Python. The LLM only explains anomalies the rules can't see." |
| 1:30 | Reach the Officer node → open review | "Nothing that moves money goes out without a human. Overrides need a reason, and that becomes training and eval data." |
| 1:50 | Approve → Comms → Audit | "The letter reflects the human's decision, not the AI's." |
| 2:10 | Run Scenario C | "Injected instructions in a bill are caught at the gate, before any model reads them." |
| 2:30 | Open `/observability` | "Each agent is pinned to a model by its free-tier quota. The router reads rate-limit headers, falls back, and tracks shadow cost. Evals: 11 of 12 passing." |
| 2:50 | Close | "Next I'd add pgvector retrieval, an underwriting agent, and model A/B evals." |

### Questions to prepare for
- *Why one node per request?* Serverless time limits, resumability, and it makes the UI honest.
- *Why not LangGraph?* A hand-written executor in ~150 lines that I can explain fully; the pattern maps one-to-one if the team uses LangGraph.
- *How do you stop hallucinated coverage?* Answers come only from retrieved clauses, citations are validated against the retrieved set, and low confidence escalates to a human.
- *What happens at the rate limit?* Header-aware buckets, wait-or-fallback, vision has no fallback so it goes to a human, and Replay mode for demos.
- *How would this go to production?* Private model hosting or an enterprise LLM gateway, SSO/RBAC, a document store with retention policies, a feedback loop from overrides into evals, and canary rollouts by line of business.
