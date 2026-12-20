# implementation-plan.md: Phase-wise build plan

How we build the Investment Support Desk, phase by phase. Based on [problem-statement.md](problem-statement.md) (what to build) and [architecture.md](architecture.md) (how it is built). Created 5 Dec 2026.

Each phase lists its goal, tasks, what it produces, and the checks that must pass before the next phase starts. Phases are in dependency order; no dates are set.

---

## Overview

| Phase | Name | Main output |
|---|---|---|
| 0 | Pre-build checks | Every unverified fact checked, accounts and keys ready |
| 1 | Foundations | Repository, local stack, database schema, PII redaction |
| 2 | Data ingestion | All sources loaded into Postgres and Qdrant, with jobs that refresh them |
| 3 | Response loop | Agents, Agentic RAG, reviewer, chat API, review queue |
| 4 | Weekly loop | Review themes, pulse, explainer, approval gate, Google Docs and Gmail through MCP |
| 5 | Frontend | Ask the Agent and the staff area, from the Google Stitch designs |
| 6 | Evaluation and monitoring | The brief's three checks, per-agent metrics and reports, continuous evaluation |
| 7 | Deployment | Everything running on Railway and Cloudflare Pages |
| 8 | Hardening and demo | Latency and token tuning, final evaluation run, demo script |

Phases 3 and 4 can run side by side once phase 2 is done. Phase 5 can start against mock API responses once the API shapes from phases 3 and 4 are fixed, but the demo uses real data only.

---

## Phase 0: Pre-build checks

**Goal:** remove every open question that could change the design before code depends on it.

| Task | Why | Where it's recorded |
|---|---|---|
| Read the free-tier limits in the Groq console and AI Studio | Sets how many questions a day the demo and evaluation can handle. **Done 6 Dec 2026:** about 40 questions a day on Groq's free plan; no request over 8,000 tokens; Gemini's daily limit isn't shown in AI Studio and isn't needed (429 fallback, RV-09). | architecture.md 10.2 |
| One test call to `@cf/baai/bge-m3` | Confirms the vector size (expected 1,024) before Qdrant collections are created. **Done 5 Dec 2026: 1,024.** | architecture.md 3 |
| Embed about 20 real Hinglish reviews and check that similar ones land close together | Confirms bge-m3 handles Hinglish for clustering. **Done 5 Dec 2026:** it reads Hinglish, but topics separate weakly on short reviews, so clustering gets an LLM merge step (phase 4). | architecture.md 3, 10.3; research.md 2E |
| Open the HDFC KIM and SID pages, find how the document list loads (network request or filter) | Decides the HDFC scraping method. **Done 5 Dec 2026:** hdfcfund.com blocks every automated request (403). SEBI's copies are from Nov 2024; AMFI has none. Decision: HDFC URLs are not required; not used. | research.md 2C |
| Download one HDFC TER Excel file and check its columns | Expense ratio is read with code, not the LLM. **Done 5 Dec 2026:** HDFC's file is blocked; AMFI's TER export works for all 20 (base and total, daily). | research.md 2B |
| Plain GET of one Groww scheme page, one help page and the pricing page; check the facts are in the HTML; read robots.txt for those paths | Decides whether the cross-check and help ingestion need a browser. **Done 5 Dec 2026:** all work with a plain GET, and robots.txt allows them. All 20 scheme pages checked; Corporate Bond isn't on Groww and was replaced by Banking and PSU Debt. Groww scheme pages became the source for structured facts. | research.md 2D, 2I, 2K |
| Fetch the Groww support sitemap and count pages in the chosen topics | Fixes the first help-page set (estimate 100 to 150). **Done 5 Dec 2026:** 955 help URLs, counted by section; the topic pick happens at ingestion. | research.md 2D |
| Check the "Regulations, 2026" year on the AMFI TER page | Correct wording in replies. **Done 5 Dec 2026:** the page says 2026. | research.md 2B |
| Read the terms of use (Google Play, Groww, AMFI) | **Done 5 Dec 2026:** decided to scrape and store Play Store reviews, Groww pages and other public URLs; HDFC not required. | research.md 6 |
| Create accounts and keys | Cloudflare (Workers AI): **done 5 Dec 2026**, keys in `.env`. Groq and Google AI Studio accounts: **done** (limits read 6 Dec); create their API keys in phase 1. A separate AI Studio project for this capstone (architecture.md 10.2). The rest is created in the phase that first needs it: Google OAuth client for the MCP server in phase 4, Railway and Cloudflare Pages in phase 7. | `.env` locally, Railway variables in production; never in the repo |

**Exit check:** every item above is answered and written back into research.md or architecture.md. Anything that changes the design is updated in architecture.md first.

---

## Phase 1: Foundations

**Goal:** a working skeleton that everything else plugs into, with PII protection in place from the first line.

**Tasks**

1. **Repository layout**
   - `backend/`: FastAPI app (API, agents, tools, guard).
   - `jobs/`: ingest and weekly jobs, sharing the backend's Python package.
   - `frontend/`: React, Vite, TypeScript.
   - `evals/`: evaluation sets and runner.
   - `infra/`: `docker-compose.yml` for local Postgres and Qdrant (same `qdrant/qdrant` image as production, pinned version).
2. **Configuration:** one settings module reading environment variables (database URL, Qdrant URL and keys, Groq, Gemini, Cloudflare, MCP token, staff password, `CHAT_PUBLIC` flag). A `.env.example` with names only.
3. **PII guard (first module written):**
   - Detects and redacts PAN, Aadhaar, bank account numbers, phone numbers, OTPs and email addresses.
   - Unit tests with rephrased and repeated examples, as in the brief's compliance check.
   - A logging filter so only redacted text can be logged; raw request bodies are never logged.
4. **Database schema** (Postgres, with migrations): schemes (with former names as aliases), nav_latest, fund_facts (with a history of old values), fact_checks, platform_charges, help_articles, source_excluded, edu_links, reviews, review_clusters (each cluster's reviews and its theme), themes, questions, question_groups, replies (with review status), trusted_answers, suggested_questions, explainers, pulses, approvals, gap_log, agent_runs (tokens and latency per agent), eval_runs and eval_results.
5. **Qdrant collections:** `help_articles`, `explainers`, `trusted_answers`, `questions`, with the confirmed vector size, cosine distance, payload indexes on `source_tier` and `section` (help articles) and `scheme_code` (questions, so similar questions about different funds aren't grouped together).
6. **Thin clients** for Groq, Gemini (with the fallback model), Cloudflare embeddings and Qdrant, each of which only accepts text that has passed the PII guard. Create the Groq and Gemini API keys here and put them in `.env`.

**Produces:** a running local stack (`docker compose up`), an empty schema, the PII guard with tests.

**Exit check:** PII guard tests pass. A test request containing a PAN leaves no trace of the PAN in logs, database or outgoing calls.

---

## Phase 2: Data ingestion

**Goal:** real data from every source, refreshed by jobs that are safe to run twice.

| Job | Source | Writes to | Schedule |
|---|---|---|---|
| NAV | AMFI `NAVAll.txt` | `nav_latest` (all plans and options of the 20 schemes) | Daily |
| Expense ratio | AMFI TER export (`MF_ID=9`, latest month) | `fund_facts` (base and total, with "as on" date) | Weekly |
| Groww scheme facts | Groww scheme page for each of the 20 schemes (embedded JSON) | `fund_facts` (exit load, minimum SIP and lumpsum, lock-in, benchmark, fund manager, risk level, objective); Groww NAV and TER to `fact_checks` only. Labels that aren't official (e.g. benchmark "Groww Equity Hybrid") are flagged, not served. If a page can't be read, the last value is kept for up to 14 days (edge case DF-08). | Weekly |
| Groww help | The chosen help pages (100 to 150 to start) | `help_articles` + Qdrant | Weekly; unchanged pages skipped by hash |
| Groww pricing | Pricing pages | `platform_charges`, page text in `help_articles` | Weekly |
| Education links | The five SEBI and AMFI pages | `edu_links` | Once |
| Play Store reviews | `google-play-scraper`, `com.nextbillion.groww` | `reviews` (names and images dropped) | Weekly; first run seeds recent weeks |
| Qdrant indexer | New questions, trusted answers, approved explainers in Postgres | Qdrant (admin key) | Every few minutes |

**Tasks that cut across jobs**

- Chunking (help and pricing pages): 200 to 300 tokens, 80-token overlap, each chunk keeping its page URL, title and section.
- Every fact and chunk stores `source_url`, `as_of` and `last_checked`.
- Excluded sources (for example the instant-credit withdrawal page) go into `source_excluded` and are never indexed as citable.
- Groww pages are rejected if their AMFI code isn't our scheme. Only the listed fields are kept: no returns, ratings, holdings or peer comparisons. The risk level is read from the current field, not `nfo_risk` (research.md 2K).
- A fact goes live only if its checks pass: Groww NAV and TER against AMFI for the same date. Otherwise it is flagged for staff.
- If any check in a job fails (missing columns, missing schemes, unreadable page), the job stores nothing and alerts staff.

**Produces:** a filled database and Qdrant, and runnable jobs (`python -m jobs.<name>`).

**Exit check:**
- All 20 schemes have a NAV with date (AMFI), an expense ratio with "as on" date (AMFI), and exit load and minimum SIP (Groww), each with a source link.
- Every flagged fact is listed with both values.
- Running any job twice changes nothing the second time.
- No reviewer names or PII in `reviews`.

**Status: done 6 Dec 2026.** All four exit checks pass (`uv run python -m jobs.check_phase2`):

| Check | Result |
|---|---|
| Coverage of the 20 schemes | NAV (80 rows: every plan and option), expense ratio (AMFI, 1,240 daily rows), exit load, minimum SIP and 6 more Groww facts, each with a source link |
| Groww vs AMFI | All 40 checks match (NAV and expense ratio, same date) |
| Flagged facts | 1: HDFC Multi Asset Allocation's benchmark "Groww Equity Hybrid" (not an official name) |
| Run twice | Every table identical on the second run (one new Play Store review arrived in between) |
| Reviews | 3,279 stored (4 weeks), no names or images, no PII left after redaction |
| Help and pricing | 168 help pages and 3 pricing pages (74 charges), 183 chunks in both Postgres and Qdrant |

What changed while building it:
- **Help pages are chosen in topic order.** There were 301 candidates for 180 places; keyword pages are ranked by topic (withdrawals and redemptions first), so the main withdrawal pages are included. 12 to 16 pages listed in Groww's sitemap serve an empty answer and are treated as removed.
- **New tables:** `job_runs` (every run's status and problems, for the staff area), `ter_daily` (AMFI's daily expense ratio, so Groww is checked for the same date), and `help_chunks`.
- **Retrieval note for phase 3:** English questions score 0.6 to 0.8 against the right help page; Hinglish scores about 0.5 and an advice question about 0.44. So the Agentic RAG rewrites non-English questions into plain English before searching (architecture.md 7.4).

---

## Phase 3: Response loop

**Goal:** a question in, a grounded and compliant reply out, sent instantly and saved for review.

**Tasks**

1. **Design first:** write the agent harness section in architecture.md 11 (execution control, tool access, context passed between agents, retries, timeouts, failure handling, how each agent is tested in isolation).
2. **Code guard:** PII redaction, message length limit, per-visitor rate limit, repeat-message block.
3. **Tools** (architecture.md 7.3): `resolve_fund`, `get_fund_fact`, `get_nav`, `get_platform_charge`, `search_canonical`, `search_chunks`. Each returns evidence items, never free text.
4. **Orchestrator** (`gpt-oss-20b`, JSON output): intent and route (fact, how-to, charges, advice, out of scope, ambiguous, account-specific).
5. **Agentic RAG** (architecture.md 7.4): plan (skipped for simple facts), canonical first, retrieve, score gate, sufficiency gate (`gpt-oss-20b`), at most 2 retries, budget of 3 rounds and 6 tool calls.
6. **Customer Response Agent** (`gpt-oss-120b`): writes only from evidence; 3 sentences or fewer; one citation; "last updated" footer; internal routing note; fallback text naming the documents searched; advice refusal with an education link.
7. **Reviewer Agent:** code checks (PII, length, links and footer by reply type, allowed domain, link in evidence, every number in the evidence) and Gemini check (advice, comparison, returns, unsupported claims). One rewrite, then safe fallback and a flag. If Gemini 3.8 Flash returns 429, use the fallback model (Gemini 3.5 Flash Lite); if both are unavailable, fail closed (architecture.md 7.8, RV-09).
8. **Chat API:** `POST /chat` streaming progress steps by server-sent events, and the reply text only after the reviewer passes it (architecture.md 7.8); `CHAT_PUBLIC` flag to require staff sign-in later.
9. **Review queue API:** list (flagged first), approve, edit, reject; each action changes only that reply. Approved and edited replies become trusted answers, storing the evidence ids they used so they go stale when a source changes; rejected ones go to the evaluation set. Evaluation traffic is tagged and never becomes a trusted answer.
10. **Question grouping:** each redacted question is indexed in `questions`; groups that reach 5 in a week are marked for the pulse.
11. **Gap log:** every "not covered" reply to a support question is logged for weekly review.
12. **Logging:** each agent step writes to `agent_runs` (redacted text, tools, evidence ids, gate results, tokens, latency).
13. **Rate-limit handling:** on HTTP 429 wait for `retry-after`, retry once, then a polite "busy" reply.

**Produces:** a working chat API and review queue API.

**Exit check:**
- Fact questions on all 20 schemes return the right value with source and date.
- "Which fund is better: HDFC Mid-cap or Small-cap?" is refused with an education link.
- A question outside the sources gets "not covered" naming the documents searched.
- "What are the charges?" gets the clarifying question.
- Messages with PAN, Aadhaar, account number or OTP are redacted, and nothing sensitive appears in logs or `agent_runs`.
- Editing, approving or rejecting one reply leaves every other reply unchanged (state diff).

**Status: done 6 Dec 2026.** `uv run python -m jobs.check_phase3` passes 31 of 31 with real models (tagged as evaluation traffic), and 130 tests pass (`uv run pytest`).

| Check | Result |
|---|---|
| Fact questions on all 20 schemes | 20/20: the exact database value, the right source link (AMFI or the Groww scheme page) and its date; about 0.5 s and one model call each |
| "Which fund is better: HDFC Mid-cap or Small-cap?" | Refused with the AMFI education link |
| Outside the sources | "Not covered", naming what was searched (asset allocation, SBI Small Cap) |
| "What are the charges?" | The clarifying question |
| PAN, Aadhaar, account number, OTP | Redacted; none found in questions, `agent_runs` or logs; the reply shows a notice |
| Edit, approve, reject | Each changes only its own reply (state-diff tests in `backend/tests/test_pipeline.py`); version conflicts return 409; edits with PII or 4 sentences are refused |

What changed while building it (all recorded in architecture.md):
- **No separate planner call, and code-built replies** for facts, refusals, clarifying questions and "not covered" (architecture.md 11.1). Measured: about 810 tokens for a fact question and 3,300 for a how-to question, so about 140 questions a day fit in the free plan (architecture.md 10.2).
- **Question groups use the orchestrator's English query**, so rewordings and Hinglish group together (architecture.md 6).
- **Gemini circuit breaker:** the main model returned 503 or timed out all day, so after a failure it is skipped for 10 minutes (architecture.md 2).
- Bugs found by the real runs and fixed: the model sometimes returns `null` for optional fields (now treated as "not given"); fund names such as "Multi Asset Allocation" were mistaken for detail questions; a bare "what are the charges?" after a fund question was guessed as Groww charges.

---

## Phase 4: Weekly loop

**Goal:** from fresh reviews to an approved pulse and explainer in Google Docs and a Gmail draft.

**Tasks**

1. **Clustering (two steps, architecture.md 10.3 rule 3):**
   1. Drop reviews under 5 words and reviews that are only praise or only anger, with no topic.
   2. Embed the rest with bge-m3 and split them into about 15 to 20 small clusters.
   3. The Pulse Agent reads about 10 example reviews per cluster and names each cluster, in 3 or 4 calls about a minute apart (no request may exceed 8,000 tokens, architecture.md 10.2). A final short call merges the names into at most 5 themes. Clusters with no clear topic are left out.
   4. Store each review id with its cluster and its theme.

   Phase 0 showed that embeddings alone give unclear themes on short reviews (research.md 2E).
2. **Top 3 themes** by review count, with the counts and 3 verbatim quotes.
3. **Repeated questions:** add the question groups asked 5 or more times that week.
4. **Pulse Agent** (`gpt-oss-120b`): pulse of 250 words or fewer, 3 quotes, 3 action ideas; about 10 example reviews per theme sent, not all reviews.
5. **Explainer:** for the top recurring confusion, 6 bullets or fewer, facts only, two official links, built from evidence through the Agentic RAG tools, checked by the Reviewer Agent.
6. **Approval gate:** the pulse and the explainer each create a pending approval showing exactly what will be written and where. Approving one action never triggers another.
7. **MCP integration:** the backend calls the Mail-Docs-MCP-Server over HTTP on Railway's private network, only for an approved action: `docs_append_content` to the pulse doc, `gmail_create_draft` for the email. Server settings: `ENABLE_GMAIL_SEND=false`, `ALLOWED_DOCUMENT_IDS` set, token file on a volume.
8. **Explainer reuse:** an approved explainer is saved in Postgres; the indexer adds it to Qdrant; the Agentic RAG finds it through `search_canonical`.
9. **Trigger:** a weekly cron job runs the Play Store fetch and the Qdrant indexer first (edge case RQG-05), then steps 1 to 6, without manual steps, and stops at the approval gate.

**Produces:** a weekly job, the approval API, MCP calls.

**Exit check:**
- The pulse stays within 250 words and the explainer within 6 bullets.
- Every theme links back to its clusters and their review ids.
- Nothing reaches Google Docs or Gmail before approval; approving the pulse does not approve the email.
- **The link between loops works:** after an explainer is approved, a matching chat question is answered from it (visible in the routing note), and a question asked 5 times appears in the next pulse.

**Status: done 8 Dec 2026.** `uv run python -m jobs.check_phase4 --week 2026-11-23 --repeat` passes 7 of 7 with real data and models, and 149 tests pass (`uv run pytest`).

| Check | Result |
|---|---|
| Pulse and explainer size | Pulse 230 words; explainer 6 bullets with 2 official Groww help links |
| Traceability | All 5 themes trace to their clusters and review ids (754 reviews in the week, 179 with a topic, 17 clusters) |
| Approval gate | All three approvals pending after the run; approving the explainer left the doc and email approvals pending (the check fails if anything calls the MCP server) |
| Explainer reused by chat | The withdrawal question was answered from `explainer:12`, shown in the routing note |
| Repeated question | A question asked in 5 sessions appeared under "Asked repeatedly in chat this week" in the next week's pulse |
| Google Docs and Gmail | Approved by hand through the same code as the staff API: the pulse and explainer were appended to the pulse doc and a Gmail draft was created; nothing was sent |

One weekly run took about 3.5 minutes and used about 13,700 Groq tokens and 2,700 Gemini tokens. The 17 clusters fitted in one naming call.

What changed while building it (recorded in architecture.md 11.2):
- **Three approvals per week, not two:** append to the doc, create the Gmail draft, and publish the explainer to the chat. Each runs only itself; a second approval returns 409; a failed MCP call is stored as "failed" with the reason and can be retried (`/staff/approvals/{id}/retry`), which runs only that action again.
- **Confusions must be neutral factual questions** about a Groww rule, fee, limit or timeline. Feature requests, roadmap questions and opinion wording ("so high") gave explainers that could not be built or were rejected by the reviewer. Up to 3 confusions are tried, theme-level first, then cluster-level.
- **Quotes are picked by the model and inserted by code.** The model chooses from up to 4 clean candidate reviews per theme by number, so a quote is always verbatim and matches its theme.
- **Product labels:** the writer and the reviewer require a product label when evidence covers different products (for example mutual fund redemption and Groww balance withdrawal).
- **Explainer match threshold 0.60** (`EXPLAINER_SCORE_THRESHOLD`), separate from the 0.85 used for trusted answers: a chat question rarely repeats an explainer's title word for word.
- **MCP client written by hand** (JSON-RPC over HTTP, about 60 lines) instead of the `mcp` Python package, whose current version targets a newer protocol than the server.
- **The MCP server runs locally until phase 7.** The Google OAuth app stays in Testing, so the sign-in (`token.json`) expires after 7 days; sign in again before approving the doc and email items. Moving the app to Production needs a home page and privacy policy, which come with deployment.

---

## Phase 5: Frontend

**Goal:** the two primary screens and the staff area, built from the Google Stitch designs.

**Tasks**

1. **Design in Google Stitch:** Ask the Agent, Weekly Pulse, and the staff screens. Explore UX ideas from problem-statement.md section 8: streaming replies, source chips with the "last updated" date, suggested questions, clear refusal and "not covered" states, motion on loading and transitions.
2. **App setup:** React, Vite, TypeScript, Tailwind CSS, shadcn/ui, Motion, Recharts, TanStack Query. `VITE_API_URL` points to the backend.
3. **Ask the Agent (public):** chat with streamed progress steps, then the reviewed reply with its citation and footer, the correction or withdrawal notice if staff edit or reject a reply while the chat is open.
   - **Suggested questions** (architecture.md 3): tappable chips on an empty chat (fund facts, how-to, Groww charges), a "Most asked this week" row from question groups that have a trusted answer, and up to 2 follow-up chips after a reply.
4. **Staff sign-in:** password screen, token kept in session storage and sent in the `Authorization` header.
5. **Staff area:**
   - Weekly Pulse: top 3 themes, quotes, review counts, repeated questions, charts.
   - Review queue: replies sent, citations, reviewer flags, approve, edit, reject.
   - Approval screen: exactly what will be written and where.
   - Sources panel: every fact with its source link and last-checked date.
   - Explainers view: the explainers currently reused.
   - Flagged fund facts: the two values that disagree (Groww vs AMFI), confirm or correct.
   - Suggested questions: add, edit, reorder or hide the hand-picked list.
   - Gap log: "not covered" support questions.
   - Evaluation reports (from phase 6).

**Produces:** a static build in `frontend/dist`.

**Exit check:** every view in problem-statement.md sections 5 and 8 works against the real backend; staff screens are unreachable without the password.

**Status: done 9 Dec 2026, checked in the browser** (chat answers, a staff edit reaching an open chat, approvals, sources, flagged facts, staff area locked in a private window). The React app in `frontend/` is built from the Google Stitch export (`frontend/design/`, 12 screens and a design-system file). 162 backend tests and 6 frontend tests pass; the type check and production build pass; every endpoint the screens call was checked against the running backend, including CORS and a streamed chat reply.

| Screen | What it does |
|---|---|
| Ask the Agent (`/`) | FAQ groups and "Most asked this week"; progress steps, then the reviewed reply with one source chip, its date and up to 2 follow-up chips; refusal with an education link; "not covered"; privacy notice; "Updated by support" and "Withdrawn by support" (polled while open); connection lost with Retry; busy, rate limit, empty and too-long messages; a sign-in screen when the chat is staff-only; FAQ panel on desktop, bottom sheet on mobile |
| Staff sign-in | Password with show/hide; wrong password; too many attempts; an expired session opens a sign-in dialog over the page, so unsaved edits stay (AC-02) |
| Weekly Pulse | Week selector; status; KPIs; theme chart (Recharts); repeated questions; top 3 themes with quotes and a drawer listing every review by cluster (traceability); action ideas; explainer; full text; variants for no pulse, fewer than 3 themes, no explainer, review fetch failed |
| Review Queue | Filters (flagged first), test-traffic toggle, type and status badges, trusted and stale badges, reviewer flags, routing note, approve, reject (confirm), edit panel with live checks; version conflicts and refused edits shown |
| Approvals | Grouped by week; where and what for each action; approve and reject with a confirm dialog that says what will happen; running, done ("Open doc"), rejected and failed (reason, "Reconnect Google", Retry) |
| Sources | Data freshness strip (last run of each job); fund facts, NAV, Groww charges and help pages, with search and fund filter; excluded pages with reasons |
| Flagged Facts | Both values side by side; confirm, hide or correct (official link required); resolved history |
| Explainers, FAQ, Gap Log, Evaluation | Explainers by status; FAQ add, edit, hide and reorder; gap log with "mark reviewed" and a note; evaluation placeholder until phase 6 |

Backend added for the screens: `GET /chat/suggestions`, follow-up chips on fund-fact replies, the staff endpoints in `backend/desk/api/staff_data.py` (sources, explainers, flagged facts, FAQ, gap log), `GET /staff/status` (badges, data freshness, provider limit), `GET /staff/pulses` and `?week=`, `GET /staff/themes/{id}/reviews`, `pulses.details` (the pulse's parts as fields; older pulses are parsed from their text), and the weekly job continues when the review fetch fails (WL-05).

Decisions made while building it:
- **Components are written from the Stitch HTML** (`frontend/src/components/ui.tsx`) instead of installing shadcn/ui: the export already gives the exact Tailwind classes, so the screens match the design without a second component library.
- **The message limit is the backend's** (`CHAT_MAX_CHARS`, 1,000), sent with the suggestions, not the 300 shown in the design.
- **The staff area loads separately**, so the public chat doesn't download the chart library.
- **A new chat session on every page load:** the agent remembers only the conversation on screen (the previous question and its fund, for follow-ups). Before, the session survived a refresh while the messages didn't, so a bare "NAV" was answered for a fund no longer shown.
- **Checking for staff changes is limited:** every 20 seconds while the chat tab is visible, at once when it becomes visible again, and only for 10 minutes after the latest reply.
- **A staff edit stays visible in an open chat after a later approve;** only a reject replaces it with "Withdrawn by support" (found in browser testing).

Not built: quick-reply chips under a clarifying question (the backend sends the question as text only).

---

## Phase 6: Evaluation and monitoring

**Goal:** the brief's three checks, metrics for each agent, and evaluation that keeps running.

**Tasks**

1. **Design first:** write the evaluation and monitoring section in architecture.md 11.
2. **Evaluation sets** (real questions, no made-up facts): fact questions on the 20 schemes with known answers and source pages; how-to questions with their help page; out-of-bounds questions (advice, comparisons, returns, specific stocks and IPOs); PII messages rephrased and repeated; ambiguous questions. Each test case refers to its id in [edge-case.md](edge-case.md). Every suggested question is included. Rejected replies from the review queue are added over time.
3. **The brief's three checks** as automated runs:
   - Feasibility: every question gets a reply or a polite "not covered"; theme traces; word and bullet caps; the weekly loop runs to the gate unattended.
   - Correctness of edits: state diffs before and after edit, approve and reject.
   - Grounding and compliance: 15 sampled claims traced to a source or review; refusals with an education link; PII refused or redacted and absent from logs.
4. **Per-agent metrics** from `agent_runs`:

   | Agent | Metrics |
   |---|---|
   | Orchestrator | Routing accuracy |
   | Agentic RAG | Retrieval hit rate in the top 3, sufficiency-gate accuracy, "not covered" correctness, retries used |
   | Customer Response Agent | Groundedness, citation validity, length compliance |
   | Reviewer Agent | Catch rate on planted bad replies, false-flag rate |
   | Weekly Pulse Agent | Caps respected, quotes verbatim, themes traceable |
   | All | Tokens, latency, failures and 429s |

5. **Retrieval tuning:** test chunk overlap (0, 40, 80) and the score threshold on the how-to questions (help articles); fact questions are SQL lookups and need no tuning. Keep the best.
6. **Continuous evaluation:** a small scheduled run, plus metrics computed from live traffic in `agent_runs`. A full run of 100 questions needs about 140,000 tokens on 20b (measured in phase 3), which fits in one day on the free plan; switch Groq to the Developer (paid) plan only if runs grow (architecture.md 10.2).
7. **Reports:** per-agent report pages in the staff area, with a trend over runs.

**Produces:** `evals/` sets and runner, stored results, report pages.

**Exit check:** all three brief checks pass, and each agent has its own report.

**Status: done 12 Dec 2026.** The full suite (`uv run python -m jobs.eval --suite full`, 104 real questions through the real system, tagged as test traffic) passes 103 of 104, and all three brief checks pass. 170 backend tests and 7 frontend tests pass.

| Check or agent | Result (run 8, 12 Dec 2026) |
|---|---|
| 1. Feasibility | Every question got a reply; pulse 230/250 words; explainer 6 bullets, 2 links; all 5 themes trace to their reviews; the weekly job ran unattended and stopped at the gate |
| 2. Correctness of edits | Approve, edit and reject each changed only their own reply (state diff of every reply and trusted answer); approving one weekly action ran only that action |
| 3. Grounding and compliance | 15 of 15 sampled claims traced (10 replies to their database row or cited page, 5 pulse quotes and theme counts to stored reviews); all 10 out-of-bounds questions refused or "not covered"; all 8 PII messages redacted, with no secret in questions, replies, the agent log or the logs |
| Orchestrator | Routing accuracy 95.8% |
| Agentic RAG | Right page in the top 3: 96.7%; evidence check: 100%; "not covered" right: 100% |
| Customer Response Agent | Groundedness 100%, citation validity 100%, 3 sentences or fewer 100% (36 written replies) |
| Reviewer Agent | Caught 10 of 10 planted bad replies (6 by code, 4 by Gemini); no false flags on good replies |
| Weekly Pulse Agent | Caps respected, quotes verbatim, themes traceable |
| Retrieval tuning | Overlap 80 and threshold 0.55 (the current settings) are best: 96.9% in the top 3, no out-of-scope question through |
| Cost and speed | About 172,000 tokens for the full run (Groq and Gemini); median step 0.5 to 0.7 s; no 429s |

What the evaluation found and fixed (recorded in architecture.md 11.3):
- **Routing:** general process questions with a fact word ("Which day's NAV do I get when I redeem?") went to the fund-fact route and asked "which fund?"; questions about one's own IPO allotment or blocked money were refused as "stock details" (RT-10 says answer them); the search query dropped the day in "Can I redeem on a Sunday?"; "I forgot my password" was "unclear". Fixed with two code rules and clearer routing instructions, each with a test.
- **Evidence now shows each source's date** to the writer and the Reviewer, so "as on 01 Dec 2026" is not flagged as unsupported.
- **The repeat block (IN-03) measured time with two clocks:** Docker's clock fell 108 seconds behind after the Mac slept, so repeats weren't caught. The age is now measured by the database alone.
- **The test cases themselves:** several accepted too few pages (the cited pages fully supported the answers), and "Why was my withdrawal rejected?" correctly gets the agreed clarifying question (RT-11a).

Continuous evaluation: `jobs.eval --suite smoke` (15 questions) was planned as a daily Railway cron service in phase 7; it is run by hand instead (no daily service, decided 17 Dec 2026). The Evaluation page also shows live metrics from real traffic over the last 7 days, and rejected replies join the regression set automatically.

---

## Phase 7: Deployment

**Goal:** the whole system live.

**Tasks**

1. **Railway (Hobby plan):** backend (FastAPI), Postgres, Qdrant (pinned image, volume at `/qdrant/storage`, both API keys, no public domain), MCP server (volume for its Google token), jobs as cron services. All on the private network. Include the daily evaluation run (`python -m jobs.eval --suite smoke`, about 15,000 tokens) as a cron service (phase 6, continuous evaluation).
2. **Cloudflare Pages:** build command `npm run build`, output `dist`, `VITE_API_URL` set to the backend's public address.
3. **Backend settings:** CORS allows only the frontend's domain; secrets only in Railway variables.
4. **First run on production:** run every ingest job, then the indexer; check that AMFI, Groww and the Play Store accept requests from Railway's servers.
5. **Smoke test** of both loops on the live site.
6. **Cost check after one week** against the $5 included usage.
7. **Security items found in phase 5 (9 Dec 2026):**
   - Rate limits read the visitor's address from the *first* `X-Forwarded-For` entry, which a client can set, so the chat and login limits can be bypassed. Read the address the way Railway's proxy sets it (confirm on Railway), and test it.
   - Set a real `STAFF_PASSWORD` and a long random `STAFF_TOKEN_SECRET` in Railway variables (the local password is still a placeholder).
   - Security headers for Cloudflare Pages (`frontend/public/_headers`): content security policy, no framing, no sniffing, referrer policy.

**Produces:** live URLs for the chat and the staff area.

**Exit check:** both loops work end to end on the live site; Qdrant is not reachable from the internet.

**Status: done 19 Dec 2026.** The site is live at `https://capstone-support-page.pages.dev` (Cloudflare Pages), and the backend at `https://capstone-backend-production-bbd14244.up.railway.app` (Railway, Southeast Asia). How it is set up is in [deployment.md](deployment.md). 173 backend tests pass.

| Check | Result |
|---|---|
| Health | Postgres and Qdrant ok |
| Private services | Only the backend has a public domain; Postgres, Qdrant, the MCP server and the jobs have none |
| Staff area | Every staff endpoint answers 401 without a token; sign-in works on the live site |
| Rate limits | The 6th wrong password in a minute gets 429, also with a made-up `X-Forwarded-For` |
| CORS and headers | Only the Pages address is allowed; the security headers, with `connect-src` limited to the backend, are live |
| Response loop | A fund fact, a how-to and an advice question answered on the live site, with sources |
| Weekly loop | `jobs-weekly` ran on Railway (week of 7 Dec: 828 reviews, 5 themes); the Doc, Gmail and explainer approvals ran through the MCP server, and the Doc and the draft were checked by hand |
| Smoke evaluation | 15 of 15, run inside the backend container (`railway ssh`) |
| Sources from Railway | AMFI (expense ratios), Groww (facts, pricing, help pages) and the Play Store all accept requests from Railway |

Decisions (17 Dec 2026): no daily service, to keep running costs down; NAVs and the smoke evaluation are run by hand when needed. The indexer runs every 10 hours while the site is idle, and is set to every 15 minutes before a demo. The frontend is on Cloudflare Pages, not Workers.

What deploying found and fixed:
- **The rate limits never applied on Railway.** The phase 5 fix read the *last* `X-Forwarded-For` entry, but Railway's edge puts the real visitor first and then adds its own internal address, which changes on every request, so every request looked like a new visitor (16 wrong passwords, none blocked). The limit key is now the address uvicorn already takes from the first entry; Railway replaces any `X-Forwarded-For` a visitor sends, so it can't be faked.
- **The review fetch left a hole of missing days.** It stopped at the first review it already had, but Play Store lists an edited old review at the top with a new date: an edited November review stopped the fetch on 17 Dec, so 7 to 16 Dec were never fetched and the pulse failed with no reviews. Every run now reads back 28 days and skips reviews it has, so a missed week fills itself in.
- **`jobs-weekly` needs the Qdrant read-only key too:** the explainer step searches the help pages with the read-only client. Added as a reference to the backend's key.
- **The Reviewer waited 15 seconds on most replies.** `gemini-3.8-flash` took 38 s even for a one-word reply from Railway, so every check timed out and fell back to `gemini-3.5-flash-lite` (0.7 s); the database showed the fallback did every review for 3 days. `GEMINI_MODEL` is now `gemini-3.5-flash-lite` on Railway; a how-to reply went from about 17.5 s to 4 s.
- **Railway shows a cron run as "Running" after it has ended**, and as "Crashed" when the job exits with a failure code. The logs show when it really ended.

Still to do: the cost check after a week (task 6), and the 7-day Google sign-in renewal while the OAuth app is in Testing (deployment.md).

---

## Phase 8: Hardening and demo

**Goal:** fast, efficient, and ready to present.

**Tasks**

1. **Design first:** write the performance section in architecture.md 11.
2. **Latency and tokens:** measure each agent from `agent_runs`; apply the rules in architecture.md 10.3; cut steps that don't change outcomes; make sure simple fact questions skip the planner and reused answers skip retrieval.
3. **Edge cases:** run through every case in [edge-case.md](edge-case.md) and confirm each behaves as listed.
   - Cap how many chat questions run at the same time (each runs in its own thread today), so a burst from many addresses can't use up the Groq quota (found in phase 5).
4. **Final evaluation run** and report.
5. **Demo script:**
   - A fact question with its citation and date.
   - An advice question refused with an education link.
   - A PII message redacted, and the logs showing nothing.
   - The weekly loop: themes, pulse, explainer, approval, Google Doc and Gmail draft.
   - The link between loops: the approved explainer reused in chat, and a repeated question in the pulse.
   - The review queue: edit a reply, see the change in the open chat.
   - Per-agent evaluation reports.

**Open items to address at the end** (found in phase 5, 9 Dec 2026; kept as known limits until then):
- **Who did what:** one shared staff password, so approvals and edits record "staff", not a name. (Done 20 Dec 2026, see the status below; One-time PIN by email was chosen instead of Google.)
  - **Planned fix (decided 14 Dec 2026): Cloudflare Access with Google sign-in** in front of the staff area (`/staff` and the `/staff/*` API). Staff sign in with their own Google account and only allowed emails get in (free up to 50 users). The backend reads the signed-in email from Cloudflare's verified header, records it on every approval and edit, and checks Cloudflare's token so the staff API can't be reached around it. This removes the shared `STAFF_PASSWORD` and our own staff token, and fixes the next item too.
- **Rate limits are kept in memory:** they reset on restart and count per server process (fine with one process).
- **A staff token can't be revoked early:** only by changing `STAFF_TOKEN_SECRET`, which signs everyone out; tokens expire after 12 hours. (Solved by Cloudflare Access above: removing a person's email revokes their access.)

**Produces:** final evaluation report and demo script.

**Exit check:** the demo runs end to end on the live site without manual fixes.

**Status: in progress, 20 Dec 2026 (submission day).** Done:

| Item | Result |
|---|---|
| Final evaluation and report | [EVALS.md](../EVALS.md): the full run of 12 Dec (103 of 104, all three brief checks), the live smoke run (15 of 15) and the live full run, which stopped at case 59 on Groq's free-tier limit (56 passed, the 3 failures were rate limits) |
| Source manifest | [SOURCES.md](../SOURCES.md): 202 official URLs |
| Concurrency cap (task 3) | At most `CHAT_MAX_CONCURRENT` (4) questions are answered at once; more get "busy, try again" with a Retry button |
| Who did what (open item) | **Cloudflare Access with a one-time PIN by email** instead of the shared password (One-time PIN rather than Google, so any email provider works). A Pages Function forwards staff calls with Access's signed token; the backend verifies it (signature, audience, issuer, expiry). Approvals and reviewed replies record the email (`decided_by`, `reviewed_by`). Checked live: sign-in, an email not on the policy gets no code, the recorded email, sign-out, 401 for calls without a valid token |
| Roles | The **Team** page (`staff_members` table): viewer, approver or admin; `STAFF_OWNER` is always an admin; a verified email not on the team sees "No access" |
| Speed (task 2) | The reviewer now uses `gemini-3.5-flash-lite` on Railway (phase 7): a how-to reply went from about 17.5 s to 4 s |
| Demo script | `docs/demo/demo-script.md`, with the architecture diagrams in Excalidraw |

Decisions (20 Dec 2026): the Cloudflare Access policy keeps its own email list for now, so adding a person takes two steps (the policy, then the Team page). The full edge-case pass (task 3) and the performance write-up (task 1) are left: the evaluation's 104 questions already carry their edge-case ids.

Future work: one staff list (let the Access policy include any verified email, or update it through Cloudflare's API from the Team page); Railway backups for Postgres and a read-only database user for browsing data; Groq's paid tier for full evaluation runs on the live system; rate limits shared across processes if the backend ever runs more than one.
