# DocFlow: AI reimbursement agent for student organizations

A member uploads a receipt and says what it was for. An agent reads the receipt, calls tools to check the
org's remaining budget, its spending rules and past requests for duplicates, then recommends **approve**,
**reject** or **needs info**, with a reason tied to each tool result, and drafts a reply to the member.
The treasurer reviews the receipt beside the checks and decides in one click. Every decision is logged.

**Stack:** Next.js 16 (TypeScript, Tailwind) on Vercel · FastAPI + SQLAlchemy + Alembic on AWS Lambda
(container image) · PostgreSQL · S3 · Gemini (vision + agent) with OpenAI as a comparison model · Langfuse
tracing · pytest + GitHub Actions with an eval gate.

## How it works

```mermaid
flowchart LR
  M[Member: upload receipt] --> API[FastAPI]
  API --> S3[(S3)]
  API --> X[Extract: vision LLM -> Pydantic schema<br/>retry once, else treasurer]
  X --> B[Basic checks in code<br/>items = subtotal, subtotal+tax = total,<br/>date valid, claim <= total]
  B --> A[Agent loop, hand-written<br/>max 6 tool calls]
  A -->|get_budget| T1[(budgets)]
  A -->|check_policy| T2[(org rules, evaluated in code)]
  A -->|find_duplicates| T3[(past requests)]
  A -->|get_member_history| T4[(member history)]
  A --> D[submit_decision: Pydantic schema]
  D --> G[Guardrail in code:<br/>any failed hard rule -> no approval]
  G --> Q[Treasurer inbox]
  Q --> DEC[(decisions: agreed? reply edited?)]
```

One principle runs through the design: **the LLM does what needs judgment** (reading the receipt, labelling
item types, picking a budget category, checking the purpose makes sense, writing the reply); **code does
everything that must be exact** (math, budget numbers, rule checks, the final guardrail). The agent can't mark
anything paid, and a timeout, an invalid decision or too many tool calls sends the request to the treasurer
with no recommendation. Requests never disappear.

| Piece | Where |
|---|---|
| Agent loop (no framework) | [backend/app/agent/loop.py](backend/app/agent/loop.py) |
| Tools (scoped to the org) | [backend/app/agent/tools.py](backend/app/agent/tools.py) |
| Spending rules as structured settings | [backend/app/policy.py](backend/app/policy.py) |
| Guardrail | [backend/app/guardrail.py](backend/app/guardrail.py) |
| Versioned prompts | [backend/app/prompts/](backend/app/prompts/) |
| Model clients (Gemini, OpenAI, rules-only baseline) | [backend/app/llm/](backend/app/llm/) |
| Pipeline | [backend/app/pipeline.py](backend/app/pipeline.py) |
| Treasurer review screen | [frontend/src/app/inbox/[id]/page.tsx](frontend/src/app/inbox/[id]/page.tsx) |
| Evals and CI gate | [evals/](evals/) · [.github/workflows/ci.yml](.github/workflows/ci.yml) |

## Run it locally

Requirements: Python 3.12 with [uv](https://docs.astral.sh/uv/), Node 22.

```bash
# API (SQLite + local file storage by default)
cd backend
cp .env.example .env            # add GEMINI_API_KEY to read real receipts
uv sync
uv run uvicorn app.main:app --port 8010

# optional: a demo org with 13 realistic requests
uv run python scripts/seed_demo.py --treasurer you@umd.edu --member friend@umd.edu

# Web app
cd ../frontend
cp .env.example .env.local      # set NEXTAUTH_SECRET; API_URL=http://localhost:8010
npm install
npx next dev -p 3010
```

Open http://localhost:3010 and use the **Local dev login** box (on when `DEV_LOGIN=true`, never in
production builds). Without a Gemini key the agent falls back to the rules-only baseline, and uploads go to
the treasurer for manual field entry.

With Docker: `docker compose up --build` starts Postgres and the API on port 8010 and runs the migrations.

## Evaluation

The two jobs are evaluated separately. See [evals/README.md](evals/README.md) and the experiment record in
[evals/RESULTS.md](evals/RESULTS.md).

- **Decisions:** 78 labelled scenarios (clean approvals, food over the per-person cap, alcohol, duplicates,
  over budget, over-claims, old receipts, purpose mismatches, missing pre-approval, bad receipt math). Every
  label is checked against the code's own rules before a run. Metrics: violation recall (the most important
  number), hard-rule recall, decision accuracy, false-reject rate, category accuracy, tool calls, cost and latency.
- **Extraction:** a fixed subset of public CORD-v2 receipts (plus SROIE and your own private receipts).
  Metrics: field accuracy, line-item F1, documents fully correct.
- **Experiments:** models compared, tools vs one stuffed prompt (`--mode stuffed`), guardrail on vs off
  (`--no-guardrail`), and prompt versions (`--prompt decision_v2`).
- **Simulated pilot:** 3 synthetic orgs, 135 receipt photos through the real API, real model, oracle treasurer
  ([docs/simulation.md](docs/simulation.md)). It measures the system, not people.
- **CI gate:** every PR runs the scenario set. It fails if hard-rule recall drops below 100%, and with a model
  key if violation recall drops below 100% or decision accuracy drops more than 2 points.

### Results so far (Gemini 3.5 Flash-Lite)

| | Result |
|---|---|
| Decision scenarios (78) | 100% violation recall, 100% accuracy, $0.0019 and 1.5 s per decision |
| Same, one stuffed prompt instead of tools | 84.6% accuracy; without the guardrail, violation recall drops to 92.9% |
| Cheaper model (2.5 Flash-Lite) | 98.2% violation recall: approved one purpose mismatch, which no code rule can catch |
| Real receipts (CORD, 40) | 94.7% field accuracy, 0.92 line-item F1, $0.0011 per receipt |
| Simulated pilot (135 photos, 3 orgs) | 76/76 violations caught, 97.8% exactly right, $0.0033 and 5.7 s per request |

## Deploying

See [docs/deploy.md](docs/deploy.md). It runs on free tiers: the API on AWS Lambda behind a Function URL
(receipts processed by an asynchronous self-invocation), Neon Postgres, S3, Vercel, Google OAuth and Langfuse.
One setup script creates the AWS side, including a $5 budget alert, and every merge to `main` deploys.
Expected cost: under $1/month for AWS, plus a few dollars of Gemini usage per semester.

## Privacy

Sign-in is required and every query is scoped to the caller's org. Receipts are stored encrypted in S3 and
served through short-lived signed URLs. Members can delete their requests or their whole account, and the app
explains what it stores at `/privacy`. Real users' receipts never go in the public repo (`evals/data/` is
git-ignored).

## Measuring impact

[docs/impact.md](docs/impact.md) is the protocol for finding treasurers, timing the "before", and reading
the "after" from the app's own decisions table (agreement rate, reply edit rate, review time, time to reply).
Keep measured numbers and estimates separate.
