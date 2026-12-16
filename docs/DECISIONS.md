# Decisions

One line per decision not covered by the docs: date, decision, reason.

- 2026-12-16 — Repo root is `claimpilot/`; the source docs were copied into `docs/`. Reason: IMPLEMENTATION §1 layout; originals sat in the parent folder.
- 2026-12-16 — Removed a real insurer's name from the copied `docs/ARCHITECTURE.md` disclaimer line. Reason: MASTER_PROMPT forbids real insurer names anywhere.
- 2026-12-16 — Production routing uses a `vercel.json` rewrite (`/api/py/(.*)` → `/api/index.py`) instead of a Next.js rewrite to `/api/`; Next rewrites are dev-only. Reason: IMPLEMENTATION's `/api/` destination drops the function target; vercel.json rewrites are the documented way to reach a Python function. Verify on first deploy.
- 2026-12-16 — Local Python is 3.13; `.python-version` pins 3.12 for Vercel. Reason: only 3.13 installed locally; code must stay 3.12-compatible.
- 2026-12-16 — `@vitejs/plugin-react@4` and `@types/node@22`. Reason: latest plugin-react needs Vite 8 peers; Vitest 5 needs `@types/node` ≥ 22.
