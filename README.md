# Investment Support Desk (AGB C8 capstone)

A multi-agent system with Agentic RAG for Groww: a weekly loop (Play Store reviews → themes → pulse and explainer → approval → Google Docs and Gmail) and a response loop (investor questions → cited, compliance-checked replies).

- What we are building: [docs/problem-statement.md](docs/problem-statement.md)
- How it is built: [docs/architecture.md](docs/architecture.md)
- Build plan: [docs/implementation-plan.md](docs/implementation-plan.md)
- Edge cases: [docs/edge-case.md](docs/edge-case.md)

## Layout

| Folder | What |
|---|---|
| `backend/desk/` | Shared Python package: settings, PII guard, database schema, clients, API |
| `backend/migrations/` | Database migrations (Alembic) |
| `backend/tests/` | Tests |
| `jobs/` | Scheduled and one-off jobs (`uv run python -m jobs.<name>`) |
| `evals/` | Evaluation sets and runner (phase 6) |
| `frontend/` | React app for Cloudflare Pages (phase 5) |
| `infra/` | Local Docker stack (Postgres and Qdrant) |

## Run locally

Needs Docker Desktop (running), [uv](https://docs.astral.sh/uv/) and a filled-in `.env` (copy `.env.example`; never commit `.env`).

```bash
uv sync                                                              # install Python dependencies
docker compose -f infra/docker-compose.yml --env-file .env up -d     # Postgres (port 5433) and Qdrant (port 6333)
uv run alembic upgrade head                                          # create or update the tables
uv run python -m jobs.setup_qdrant                                   # create the Qdrant collections
uv run pytest                                                        # all tests (integration tests need the stack)
uv run uvicorn desk.api.main:app --reload                            # API on http://127.0.0.1:8000/health
```

## Load the data (phase 2)

```bash
uv run python -m jobs.run_all          # every job in order (first load takes about 10 minutes)
uv run python -m jobs.check_phase2     # coverage, flagged facts, review PII, and a data snapshot
```

| Job | Source | Schedule |
|---|---|---|
| `jobs.seed` | The 20 schemes, excluded pages, education links | Once (safe to rerun) |
| `jobs.nav` | AMFI NAV file | Daily |
| `jobs.ter` | AMFI expense ratio data | Weekly |
| `jobs.groww_facts` | Groww scheme pages (checked against AMFI) | Weekly |
| `jobs.pricing` | Groww pricing pages | Weekly |
| `jobs.help_pages` | Groww Help Center (chosen topics) | Weekly |
| `jobs.reviews` | Play Store reviews | Weekly, before the pulse |
| `jobs.indexer` | New questions, trusted answers, approved explainers → Qdrant | Every few minutes |

Every run is recorded in the `job_runs` table (ok, partial or failed). Jobs are safe to run twice.

Postgres runs on port **5433** locally, because 5432 is often taken by other projects. Both ports are bound to 127.0.0.1 only.

## API (phases 3 and 5)

| Endpoint | Who | What |
|---|---|---|
| `POST /chat` | Anyone (or staff only if `CHAT_PUBLIC=false`) | Ask a question. Streams progress steps by server-sent events, then the reviewed reply |
| `GET /chat/sessions/{session_id}/replies` | Same | Staff corrections or withdrawals for an open chat |
| `POST /staff/login` | Staff | Shared password from `STAFF_PASSWORD`; returns a token valid for 12 hours |
| `GET /staff/queue` | Staff | Review queue, flagged replies first, paged |
| `POST /staff/replies/{id}/approve`, `/edit`, `/reject` | Staff | Each needs the reply's current `version`; approved and edited replies become trusted answers |
| `GET /chat/suggestions` | Same as `/chat` | Starter questions and "Most asked this week" |
| `GET /staff/sources`, `/staff/explainers`, `/staff/gaps` | Staff | Sources panel, explainers the chat reuses, "not covered" gap log |
| `GET /staff/flagged-facts`, `POST /staff/flagged-facts/{id}/resolve` | Staff | Groww vs AMFI problems: confirm, hide or correct (with an official link) |
| `GET/POST /staff/suggestions`, `PATCH /staff/suggestions/{id}`, `POST /staff/suggestions/order` | Staff | Edit, hide and reorder the suggested questions |

Set `STAFF_PASSWORD` (and `STAFF_TOKEN_SECRET`) in `.env` before signing in. Run the phase 3 exit check with real models: `uv run python -m jobs.check_phase3`.

## Weekly loop (phase 4)

```bash
uv run python -m jobs.weekly                        # last full week: fetch reviews, index, build pulse and explainer
uv run python -m jobs.weekly --week 2026-11-23 --skip-fetch   # a given week (a Monday), without refetching
uv run python -m jobs.check_phase4 --week 2026-11-23 --repeat # phase 4 exit check
```

The job stops at three pending approvals. Staff review them with `GET /staff/approvals` and run each one with `POST /staff/approvals/{id}/approve` (or `/reject`). If one fails (for example the Google sign-in expired), sign in again and run it again with `POST /staff/approvals/{id}/retry`; check the doc first, since a timed-out append may already have been written.

| Approval | What it does |
|---|---|
| `docs_append` | Appends the pulse and explainer to the Google Doc in `PULSE_DOC_ID` |
| `gmail_draft` | Creates a Gmail draft to `PULSE_EMAIL_TO` (never sent) |
| `explainer_publish` | Lets the chat answer from the explainer |

The doc and email approvals go through the [Mail-Docs-MCP-Server](https://github.com/vikramragu/Mail-Docs-MCP-Server), run locally until deployment:

```bash
cd ../mcp-server
ENABLE_GMAIL_SEND=false npm run auth     # Google sign-in; repeat when 7 days have passed (OAuth app in Testing)
ENV=../capstone-project/.env
MCP_TRANSPORT=http MCP_HTTP_HOST=127.0.0.1 MCP_HTTP_PORT=8765 \
MCP_AUTH_TOKEN=$(grep '^MCP_AUTH_TOKEN=' $ENV | cut -d= -f2) \
ALLOWED_DOCUMENT_IDS=$(grep '^PULSE_DOC_ID=' $ENV | cut -d= -f2) \
ENABLE_GMAIL_SEND=false npm start
```

In this project's `.env`: `MCP_URL=http://127.0.0.1:8765/mcp`, `MCP_AUTH_TOKEN` (any long random value, for example from `openssl rand -hex 32`), `PULSE_DOC_ID` (the part of the doc link between `/d/` and `/edit`) and `PULSE_EMAIL_TO`.

## Frontend (phase 5)

```bash
uv run uvicorn desk.api.main:app --reload     # backend on http://127.0.0.1:8000
cd frontend && npm install && npm run dev      # app on http://localhost:5173 (staff area at /staff)
npm test                                       # screen tests with a mocked backend
VITE_API_URL=https://<backend> npm run build   # static build in frontend/dist; fails without VITE_API_URL
```

The screens are built from the Google Stitch export in `frontend/design/`. The dev server uses `localhost:5173`, the address the backend allows by default (`CORS_ORIGINS`).

## Evaluation (phase 6)

```bash
uv run python -m jobs.eval --suite full        # every set, about 100 questions (~130k Groq tokens, ~30 minutes)
uv run python -m jobs.eval --suite smoke       # about 15 questions: the daily scheduled run
uv run python -m jobs.eval --suite reviewer    # planted bad replies and good replies (Gemini only)
uv run python -m jobs.eval --suite pulse       # the latest pulse: caps, quotes, traces (no model)
uv run python -m jobs.eval --suite retrieval   # chunk overlap and score threshold (embeddings only)
```

The cases are in `evals/cases/` (each tagged with its edge-case id); fund facts, FAQ questions and rejected replies are added from the database at run time. Results go to `eval_runs` and `eval_results`, and the staff Evaluation page shows the three brief checks, a report per agent with its trend, retrieval tuning, failing cases and live metrics.

## Rules that the code enforces

- Every piece of user text passes the PII guard (`desk.guard.redact`) first. The Groq, Gemini, Cloudflare and Qdrant clients accept only redacted text and raise `UnredactedTextError` otherwise.
- Every log record is redacted, including tracebacks and library logs.
- The backend uses Qdrant's read-only key; only jobs use the admin key.
