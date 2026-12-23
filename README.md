# Investment Support Desk

A multi-agent system with **Agentic RAG** that runs the support and product-feedback loop
for **Groww** investors. It answers questions about 20 HDFC mutual funds, how to do things
on the Groww app and Groww's charges, with **one official source and a date on every
answer**, and turns Play Store reviews into a **weekly product pulse** that goes to Google
Docs and a Gmail draft **only after a person approves it**.

Two loops, connected:

- **Response loop:** an investor asks a question → agents route it, gather evidence, write
  at most 3 sentences and check them → the reply is sent instantly and saved for staff to
  review afterwards.
- **Weekly loop:** fresh Play Store reviews → themes → a one-page pulse (≤ 250 words, 3
  quotes, 3 actions) and a factual explainer (≤ 6 bullets, 2 official links) → staff
  approve each action → Google Doc, Gmail draft, and the explainer becomes a source the
  chat reuses.

**The output, in short:** investors get facts, never advice. Every number comes from AMFI,
the Groww scheme page or a Groww help page, with its link and date, and anything outside
the sources gets an honest "not covered" naming what was searched. Product teams get one
page a week on what users complain about, traced to real reviews, plus the questions
investors keep asking.

> **Status:** phases 0 to 6 of the [implementation plan](docs/implementation-plan.md) are
> done: data ingestion, the response loop, the weekly loop, the frontend and evaluation.
> Phase 7 (deployment on Railway and Cloudflare Pages) is in progress; the steps are in
> [docs/deployment.md](docs/deployment.md). The last full evaluation passed **103 of 104**
> questions and all three of the brief's checks.

## Contents

- [Architecture](#architecture)
- [The agents](#the-agents)
- [Why it is built this way](#why-it-is-built-this-way)
- [Data](#data)
- [Evaluation](#evaluation)
- [Tech stack](#tech-stack)
- [Run it locally](#run-it-locally)
- [Configure](#configure)
- [Jobs](#jobs)
- [API](#api)
- [Deploy](#deploy)
- [Development](#development)
- [Project layout](#project-layout)
- [Documentation](#documentation)
- [Limitations](#limitations)

## Architecture

### System

```mermaid
flowchart LR
    V["Investor<br/>Ask the Agent"]
    S["Staff"]

    subgraph CF["Cloudflare"]
        FE["Pages: React app<br/>chat · staff area"]
        ACC["Access<br/>email + one-time code"]
        FN["Pages Function<br/>/api/staff pass-through"]
    end

    subgraph RW["Railway (private network)"]
        API["FastAPI backend<br/>harness + agents"]
        JOBS["Cron jobs<br/>indexer · weekly"]
        PG[("Postgres<br/>facts · replies · pulses ·<br/>evals · staff team")]
        QD[("Qdrant<br/>help pages · explainers ·<br/>trusted answers · questions")]
        MCP["Mail-Docs-MCP-Server"]
    end

    GROQ["Groq<br/>gpt-oss-20b · gpt-oss-120b"]
    GEM["Gemini<br/>reviewer"]
    CFAI["Cloudflare Workers AI<br/>bge-m3 embeddings"]
    SRC["AMFI · Groww pages ·<br/>Play Store reviews"]
    GW["Google Doc ·<br/>Gmail draft"]

    V --> FE
    S --> ACC --> FE
    FE -- "chat: HTTPS, streamed replies" --> API
    FE -- "staff calls" --> FN
    FN -- "signed Access token,<br/>checked by the backend" --> API
    API --> PG
    API -- "read-only key" --> QD
    API -- "redacted text only" --> GROQ
    API --> GEM
    API --> CFAI
    JOBS --> PG
    JOBS -- "admin key" --> QD
    JOBS -- "scrape" --> SRC
    API -- "approved actions only<br/>bearer token" --> MCP
    MCP -- "OAuth" --> GW
```

The agents are Python functions inside the backend process. The models on Groq and Gemini
never call tools or touch data: our code sends each one a single job (classify, judge,
write or check) with only the text it needs, checks the answer, and decides the next step.

### Response loop

```mermaid
flowchart LR
    Q["Question"] --> G{"Guard<br/>length · rate ·<br/>repeat · PII"}
    G --> O["Orchestrator<br/>intent · funds ·<br/>search query"]
    O --> R{"Route<br/>(code)"}
    R -- "fund fact" --> F["Database lookup<br/>AMFI · Groww"]
    F --> T["Reply built<br/>by code"]
    R -- "how-to · charges" --> RAG["Agentic RAG<br/>search · score gate ·<br/>evidence check · retry"]
    RAG --> W["Response Agent<br/>≤ 3 sentences,<br/>one citation"]
    W --> REV{"Reviewer<br/>code checks +<br/>Gemini"}
    REV -- "fails: one rewrite" --> W
    R -- "advice · unclear ·<br/>greeting" --> X["Refusal, clarifying<br/>question or short<br/>reply (code)"]
    T --> OUT["Send + save<br/>for staff review"]
    REV -- "passes" --> OUT
    X --> OUT

    classDef llm fill:#c6d7f2,stroke:#2c5bbf,color:#1b2a2f
    classDef gate fill:#f4cf86,stroke:#8a4a24,color:#1b2a2f
    classDef code fill:#bfe6d6,stroke:#1d7f80,color:#1b2a2f
    class O,RAG,W llm
    class G,REV gate
    class F,T,X,R code
```

Blue: a model call. Amber: a gate. Green: code only. A fund-fact question makes **one**
model call (the Orchestrator); the value, link and date come straight from the database.

### Weekly loop

```mermaid
flowchart LR
    F["Fetch Play Store<br/>reviews"] --> P["Topic filter<br/>+ PII redaction"]
    P --> E["Embed<br/>bge-m3"] --> K["Cluster<br/>KMeans"]
    K --> N["Name clusters,<br/>merge into ≤ 5 themes"]
    N --> PU["Pulse<br/>≤ 250 words,<br/>verbatim quotes"]
    N --> EX["Explainer<br/>RAG evidence +<br/>Reviewer"]
    PU --> A{"3 approvals<br/>(staff)"}
    EX --> A
    A -- "approve" --> D["Google Doc"]
    A -- "approve" --> M["Gmail draft"]
    A -- "approve" --> C["Explainer reused<br/>by the chat"]

    classDef llm fill:#c6d7f2,stroke:#2c5bbf,color:#1b2a2f
    classDef gate fill:#f4cf86,stroke:#8a4a24,color:#1b2a2f
    classDef mcp fill:#bfe6d6,stroke:#1d7f80,color:#1b2a2f
    class N,PU,EX llm
    class A gate
    class D,M mcp
```

The loops are linked both ways: an approved explainer becomes a canonical source the chat
answers from, and a question asked in 5 or more chat sessions in a week appears in the next
pulse.

## The agents

| Agent | Model | What the model does | What code does |
| --- | --- | --- | --- |
| **Orchestrator** | Groq `openai/gpt-oss-20b` | Reads the message (English or Hinglish) and fills a fixed form: intent, funds, facts, plan, an English search query | Checks the answer, applies safety rules (advice words, unclear withdrawals, own IPO questions), picks the route |
| **Agentic RAG** | Groq `gpt-oss-20b` + Cloudflare `bge-m3` | Judges whether the evidence answers the question, and rewrites the search if not | Searches approved answers first, then help pages; drops weak matches (score gate 0.55); at most 2 retries, 3 rounds, 6 tool calls |
| **Customer Response Agent** | Groq `openai/gpt-oss-120b` | Writes ≤ 3 sentences from the evidence and picks the citation | Fund facts skip it: the reply is built from the database row |
| **Reviewer Agent** | Code + Gemini (`gemini-3.5-flash-lite` on Railway; code default `gemini-3.8-flash`) | Checks for advice, comparisons, returns, unsupported claims, mixed products | Checks PII, length, links, the citation's domain, and that every number is in the evidence; one rewrite, then a safe "not covered" and a flag; fails closed if Gemini is down |
| **Weekly Pulse Agent** | Groq `gpt-oss-120b` | Names clusters, merges themes, writes the headline and actions, picks quotes by number | Counts, filters, clusters, inserts quotes word for word, enforces the 250-word cap, creates the approvals |

The harness around them is a fixed pipeline: agents never choose the next step. Budgets,
retries, timeouts and the failure path for each step are in
[docs/architecture.md §11.1](docs/architecture.md).

## Why it is built this way

| Decision | Why |
| --- | --- |
| **Facts are read by code, never written by a model** | NAV, expense ratio, exit load and minimum SIP come from AMFI files and Groww's embedded page data. A model can't misstate a number it never writes. |
| **Rules are enforced in code, not only in prompts** | Advice refusals, PII redaction, the 3-sentence limit, one citation and the caps are code checks, so a model's mistake can't get past them. |
| **Models classify and write; code decides the next step** | Every question follows the same checked path, so each step can be tested and measured, and one fact question costs about 810 tokens. |
| **The reply is shown only after the Reviewer passes it** | The chat streams progress steps, never unchecked text. |
| **Fail closed** | If Gemini is down, written replies get "busy" instead of going out unchecked; database facts still go out. |
| **Personal data is removed before anything leaves the guard** | PAN, Aadhaar, account numbers, OTPs, phones and emails are redacted before storage, embedding or any model call; the clients refuse unredacted text. |
| **Nothing reaches Google without a person** | Each weekly action (Doc, Gmail draft, explainer) has its own approval; approving one never runs another. The MCP server runs with sending disabled. |
| **Staff review happens after sending** | Replies are instant. Approve or edit turns a reply into a trusted answer the chat reuses; reject withdraws it from an open chat and adds its question to the regression tests. |
| **Groww is checked against AMFI** | Groww's NAV and expense ratio must match AMFI for the same date, and labels that aren't official are flagged, not served. |
| **Postgres is the source of truth; Qdrant is rebuilt from it** | Vectors can always be recreated (`jobs.reindex`); no data lives only in Qdrant. |

## Data

| Data | Source | Refreshed |
| --- | --- | --- |
| NAV, all plans and options of the 20 schemes | AMFI `NAVAll.txt` | Daily |
| Expense ratio (base and total, daily) | AMFI TER export | Weekly |
| Exit load, minimum SIP and lumpsum, lock-in, benchmark, fund manager, risk level, objective | Groww scheme pages (embedded JSON), checked against AMFI | Weekly |
| 167 help pages (SIP, autopay, KYC, withdrawals, IPO, account) | Groww Help Center | Weekly, unchanged pages skipped |
| 74 charges | Groww pricing pages | Weekly |
| Play Store reviews (names and images dropped, PII redacted) | `google-play-scraper` | Weekly, before the pulse |
| Five education links for refusals | SEBI and AMFI | Once |

The 20 schemes, the source research and how everything is stored and searched:
[docs/architecture.md §4](docs/architecture.md), [docs/research.md](docs/research.md),
[docs/data-storage-and-retrieval.md](docs/data-storage-and-retrieval.md).

## Evaluation

104 real questions run through the real system (`jobs.eval`), tagged as test traffic so
they never become trusted answers or reach the pulse. Each case carries its id from
[docs/edge-case.md](docs/edge-case.md).

| Check or agent | Result (12 Dec 2026) |
| --- | --- |
| 1. Feasibility | Every question got a reply; pulse 230/250 words; explainer 6 bullets; all themes trace to reviews; the weekly job stopped at the approval gate |
| 2. Correctness of edits | Approve, edit and reject each changed only their own reply; approving one weekly action ran only that action |
| 3. Grounding and compliance | 15/15 sampled claims traced to a source or review; all out-of-bounds questions refused; no PII anywhere |
| Orchestrator | Routing accuracy 95.8% |
| Agentic RAG | Right page in the top 3: 96.7% |
| Customer Response Agent | Groundedness, citation validity and ≤ 3 sentences: 100% |
| Reviewer Agent | 10/10 planted bad replies caught, no false flags |
| Retrieval tuning | Overlap 80 and threshold 0.55 measured best |

The full report, with every question, expected outcome and reply, is in [EVALS.md](EVALS.md).
The staff **Evaluation** page shows these, a report per agent with its trend, failing cases
and live metrics from real traffic. Design: [docs/architecture.md §11.3](docs/architecture.md).

## Tech stack

| Layer | Technology | Used for |
| --- | --- | --- |
| Backend | Python 3.13, [FastAPI](https://fastapi.tiangolo.com/), Pydantic | Chat API (server-sent events), staff API, the agent harness |
| LLMs | [Groq](https://console.groq.com/) `openai/gpt-oss-20b` and `gpt-oss-120b`; Google Gemini | Routing, evidence checks, writing, the weekly pulse; the Reviewer |
| Embeddings | Cloudflare Workers AI `@cf/baai/bge-m3` (1,024 dimensions) | Search, question grouping, review clustering |
| Database | PostgreSQL 17, SQLAlchemy, Alembic | Facts, replies, pulses, approvals, the agent log, evaluation results |
| Vector store | [Qdrant](https://qdrant.tech/) | Help pages, explainers, trusted answers, questions |
| Weekly loop | scikit-learn (KMeans), google-play-scraper | Review clustering and fetching |
| Google Docs and Gmail | [Mail-Docs-MCP-Server](https://github.com/vikramragu/Mail-Docs-MCP-Server) (MCP over HTTP, bearer token) | Approved actions only |
| Frontend | React, Vite, TypeScript, Tailwind CSS, Motion, Recharts, TanStack Query | Ask the Agent and the staff area, from Google Stitch designs |
| Tests and quality | pytest (171), Vitest (7), Ruff | Unit, integration and screen tests |
| Hosting | Railway (backend, jobs, Postgres, Qdrant, MCP server), Cloudflare Pages (frontend) | See [Deploy](#deploy) |

## Run it locally

Requires Docker Desktop, [uv](https://docs.astral.sh/uv/) and Node.js 22.

```bash
git clone git@github.com:vikramragu/Capstone-Support-Page.git
cd Capstone-Support-Page
cp .env.example .env                                                  # then add your keys
uv sync                                                               # Python dependencies
docker compose -f infra/docker-compose.yml --env-file .env up -d      # Postgres (5433) and Qdrant (6333)
uv run alembic upgrade head                                           # tables
uv run python -m jobs.setup_qdrant                                    # Qdrant collections
uv run python -m jobs.run_all                                         # load every source (about 10 minutes)
uv run uvicorn desk.api.main:app --reload                             # API on http://127.0.0.1:8000
cd frontend && npm install && npm run dev                             # app on http://localhost:5173
```

The chat is at `http://localhost:5173`; the staff area at `/staff` (locally with the
password from `STAFF_PASSWORD`; on the live site with your email and a one-time code).

**Google Docs and Gmail (optional).** Approving the Doc and Gmail items needs the
[MCP server](https://github.com/vikramragu/Mail-Docs-MCP-Server) running:

```bash
cd ../Mail-Docs-MCP-Server
ENABLE_GMAIL_SEND=false npm run auth      # Google sign-in; renew every 7 days while the OAuth app is in Testing
ENV=../Capstone-Support-Page/.env
MCP_TRANSPORT=http MCP_HTTP_HOST=127.0.0.1 MCP_HTTP_PORT=8765 \
MCP_AUTH_TOKEN=$(grep '^MCP_AUTH_TOKEN=' $ENV | cut -d= -f2) \
ALLOWED_DOCUMENT_IDS=$(grep '^PULSE_DOC_ID=' $ENV | cut -d= -f2) \
ENABLE_GMAIL_SEND=false npm start
```

With `MCP_URL=http://127.0.0.1:8765/mcp` in `.env`. Sending is always off: the server can
only create drafts and append to the one allowed doc.

## Configure

Settings come from environment variables or `.env` (gitignored; see
[.env.example](.env.example)). Never commit or paste a key.

| Variable | What it is |
| --- | --- |
| `DATABASE_URL` | Postgres address (`postgresql://…` or `postgresql+psycopg://…`) |
| `QDRANT_URL`, `QDRANT_API_KEY`, `QDRANT_READ_ONLY_API_KEY` | Qdrant; the backend uses only the read-only key, jobs the admin key |
| `GROQ_API_KEY`, `GEMINI_API_KEY` | Model providers |
| `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` | Embeddings |
| `STAFF_AUTH` | `cloudflare` (email and one-time code through Cloudflare Access, used live) or `password` (local and fallback) |
| `CF_ACCESS_TEAM_DOMAIN`, `CF_ACCESS_AUD` | Cloudflare Access: your team's address and the staff application's AUD tag, used to check its signed token |
| `STAFF_OWNER` | The email that is always an admin on the Team page |
| `CF_ACCESS_API_TOKEN`, `CF_ACCESS_POLICY_ID` | Optional: lets the Team page add and remove emails on the Cloudflare Access policy itself (token with Access: Apps and Policies, Edit) |
| `STAFF_PASSWORD`, `STAFF_TOKEN_SECRET` | Password sign-in (`STAFF_AUTH=password`); tokens are signed and last 12 hours |
| `CHAT_MAX_CONCURRENT` | How many questions are answered at the same time (default 4); more get "busy, try again" |
| `CHAT_PUBLIC` | `true`: anyone can chat; `false`: staff only |
| `CORS_ORIGINS` | The frontend's address |
| `MCP_URL`, `MCP_AUTH_TOKEN` | The MCP server and its bearer token |
| `PULSE_DOC_ID`, `PULSE_EMAIL_TO` | Where approved pulses go |
| `VITE_API_URL` (frontend) | The backend's address; the build fails without it |
| `VITE_STAFF_AUTH`, `BACKEND_URL` (Cloudflare Pages) | `cloudflare` turns on email sign-in in the staff area; the Pages Function forwards staff calls to `BACKEND_URL` |

Make a random value with `openssl rand -hex 32`.

## Jobs

```bash
uv run python -m jobs.scheduled indexer   # every 5 minutes: new questions, trusted answers, explainers → Qdrant
uv run python -m jobs.scheduled daily     # AMFI NAV, then the smoke evaluation
uv run python -m jobs.scheduled weekly    # expense ratios, Groww facts, pricing, help pages, then the pulse
uv run python -m jobs.weekly --week 2026-11-23 --skip-fetch   # one week's pulse
uv run python -m jobs.eval --suite full   # 104 questions (~172k tokens); also smoke, reviewer, pulse, retrieval
uv run python -m jobs.reindex             # rebuild every Qdrant collection from Postgres
```

Every run is recorded in `job_runs` and shown on the staff Sources page. Jobs are safe to
run twice.

## API

| Endpoint | Who | What |
| --- | --- | --- |
| `POST /chat` | Anyone (staff only if `CHAT_PUBLIC=false`) | Ask a question; streams progress steps, then the reviewed reply |
| `GET /chat/suggestions` | Same | FAQ questions and "Most asked this week" |
| `GET /chat/sessions/{id}/replies` | Same | Staff corrections or withdrawals for an open chat |
| `POST /staff/login` | Staff | Returns a token valid for 12 hours |
| `GET /staff/queue`, `POST /staff/replies/{id}/approve` · `edit` · `reject` | Staff | The review queue; each action changes only that reply |
| `GET /staff/pulses/latest`, `GET /staff/themes/{id}/reviews` | Staff | The weekly pulse and the reviews behind each theme |
| `GET /staff/approvals`, `POST /staff/approvals/{id}/approve` · `reject` · `retry` | Staff | The approval gate for Google Docs, Gmail and explainers |
| `GET /staff/sources`, `/staff/flagged-facts`, `/staff/explainers`, `/staff/suggestions`, `/staff/gaps` | Staff | Sources, flagged facts, explainers, FAQ and gap log |
| `GET /staff/eval/report`, `GET /staff/status` | Staff | Evaluation reports; badges and data freshness |
| `GET /health` | Anyone | Postgres and Qdrant status, no secrets |

## Deploy

| Service | Where |
| --- | --- |
| Backend (`Dockerfile`), Postgres, Qdrant (private), MCP server (private) | Railway |
| Cron jobs: `indexer` every 10 hours (every 15 minutes before a demo), `weekly` on Mondays (same image) | Railway |
| Frontend (`frontend/`, `npm run build`) and the staff pass-through (`frontend/functions/`) | Cloudflare Pages |
| Staff sign-in: email and one-time code, only listed emails | Cloudflare Access (Zero Trust, free plan) |

Live: <https://capstone-support-page.pages.dev> (chat) and `/staff` (staff area).

Step by step, with every variable per service: [docs/deployment.md](docs/deployment.md).

## Development

```bash
uv run pytest                    # backend tests (integration tests need the local stack)
uv run ruff check . && uv run ruff format .
cd frontend && npm test && npx tsc -b
```

## Project layout

```text
backend/desk/      the Python package: API, agents and harness, guard, clients, weekly loop, evals
backend/migrations Alembic migrations
backend/tests/     backend tests
jobs/              ingest, indexer, weekly, eval, scheduled and reindex jobs
evals/cases/       evaluation questions with expected outcomes
frontend/          React app; frontend/design/ holds the Google Stitch export
infra/             local Docker stack (Postgres, Qdrant)
scripts/           one-off scripts (copy the database to Railway)
docs/              problem statement, architecture, plan, edge cases, research, deployment
```

## Documentation

| Document | What it covers |
| --- | --- |
| [problem-statement.md](docs/problem-statement.md) | What we are building, and the rules |
| [architecture.md](docs/architecture.md) | How it is built: agents, Agentic RAG, data, harness, evaluation |
| [implementation-plan.md](docs/implementation-plan.md) | The phases, their exit checks and what changed in each |
| [edge-case.md](docs/edge-case.md) | Edge cases and the expected behaviour for each |
| [data-storage-and-retrieval.md](docs/data-storage-and-retrieval.md) | What is stored where, and how it is found |
| [research.md](docs/research.md) | Data sources and the checks behind them |
| [deployment.md](docs/deployment.md) | Railway and Cloudflare Pages, step by step |
| [EVALS.md](EVALS.md) | Evals report: golden dataset, adversarial tests and scores |
| [SOURCES.md](SOURCES.md) | Source manifest: every official URL used (202) |

## Limitations

- Facts only, for 20 HDFC schemes: no advice, comparisons, returns, or stock and IPO
  details. Anything else is "not covered".
- Fund documents (KIM, SID) aren't used: HDFC's site blocks automated access, so deeper
  fund details are "not covered".
- Staff are managed on the Team page, which also updates the Cloudflare Access policy through
  Cloudflare's API. If that call fails (for example an expired token), the page says so and the
  policy must be changed by hand.
- While the Google OAuth app is in Testing, the Google sign-in for Docs and Gmail must be
  renewed every 7 days.
- Groq's free tier allows 100 requests a day to `gpt-oss-20b`, which each question uses 2 to 3
  times: about 40 questions a day. A full evaluation run needs the paid Developer tier.
