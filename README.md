# ClaimPilot

Multi-agent orchestration for general-insurance operations: a boss agent plans, specialist agents read documents, check claims and answer customers, and a human claims officer makes the final decision.

> Work in progress. Built milestone by milestone; see `docs/IMPLEMENTATION.md`.

## Setup

```bash
npm install
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
cp .env.example .env.local   # fill in GROQ_API_KEY, DATABASE_URL, DEMO_OFFICER_PIN
npm run dev:api              # FastAPI on :8000
npm run dev                  # Next.js on :3000 (proxies /api/py/*)
npm test && pytest
```

---

*Independent student project. Not affiliated with, endorsed by, or built for any insurer. All data is synthetic.*
