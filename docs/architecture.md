# architecture.md: How the Investment Support Desk is built

Based on [problem-statement.md](problem-statement.md). Detail on sources, storage and hosting lives in [research.md](research.md), [data-storage-and-retrieval.md](data-storage-and-retrieval.md) and [context.md](context.md). Created 5 Dec 2026.

---

## 1. Overview

```text
Browser
  ├─ Ask the Agent (public)  ─┐
  └─ Staff area (sign-in)    ─┤   React app on Cloudflare Pages
                               ▼
                 FastAPI backend on Railway (runs the agents)
                   ├─ Postgres          exact facts and records (source of truth)
                   ├─ Qdrant            vectors, read-only key
                   ├─ Groq              orchestrator, response, Agentic RAG, pulse agents
                   ├─ Gemini            reviewer agent
                   ├─ Cloudflare AI     embeddings (bge-m3)
                   └─ MCP server        Google Docs and Gmail drafts, only after approval

Railway cron jobs (admin key for Qdrant):
  daily    AMFI NAV
  weekly   AMFI TER, Groww scheme pages (facts + check against AMFI), Groww help and pricing, Play Store reviews, pulse
  minutes  index new questions, trusted answers and approved explainers into Qdrant
```

**Response loop:** a question goes through the code guard (PII redaction, limits), the orchestrator, the customer response agent with the Agentic RAG, and the reviewer, then the reply is sent instantly and saved to the review queue (section 7).

**Weekly loop:** fetch reviews, group them into small clusters with embeddings, have the Weekly Pulse Agent name and merge those clusters into at most 5 themes, add questions asked 5 or more times that week, write the pulse and the explainer, then wait in the approval screen before anything is written to Google Docs or Gmail.

**The link between them:** approved explainers and staff-approved replies are searched first by the Agentic RAG, and repeated questions feed the pulse.

## 2. Agents and models

The agents and their jobs are set in [problem-statement.md](problem-statement.md), section 14. These are the models each one uses.

| Use | Provider |
|---|---|
| Agents (orchestrator, pulse, response, Agentic RAG) | Groq API |
| Reviewer Agent | Google Gemini Flash, so a different model family checks the work. On Railway the main model is `gemini-3.5-flash-lite` (`GEMINI_MODEL`, changed 19 Dec 2026: `gemini-3.8-flash` took about 38 s a call from Railway, past the timeout); the code default is still `gemini-3.8-flash` (decided 5 Dec 2026). Fallback: `gemini-3.5-flash-lite`, used automatically when the main model is rate limited (429), overloaded or erroring (5xx) or takes longer than 15 seconds. After such a failure the main model is skipped for 10 minutes, so an overloaded main model doesn't add a 15-second wait to every review. On 6 Dec 2026 the main model returned 503 "high demand" while the fallback answered in about 0.5 seconds. |
| Embeddings | Cloudflare Workers AI, `@cf/baai/bge-m3` |

Every call to these three providers carries only text that has already been redacted.

## 3. Technology and key decisions (4 to 5 Dec 2026)

| Topic | Decision |
|---|---|
| Embedding model | `@cf/baai/bge-m3` on Cloudflare Workers AI: multilingual, and $0.012 per million tokens. Tested 5 Dec 2026: the vector size is **1,024**. It reads Hinglish, but on short reviews it separates topics only weakly, in English and Hinglish alike, so review themes need an LLM step (section 10.3, rule 3; results in [research.md](research.md), 2E). Replies stay in English. |
| Vector store | **Qdrant only**, chosen on purpose. pgvector is not used. Collections: `help_articles`, `explainers`, `trusted_answers`, `questions`. Questions and trusted answers are stored only after redaction. |
| Qdrant writes | The backend holds only the read-only key. Explainers, trusted answers and questions are saved in Postgres first. A background job holding the admin key embeds them and adds them to Qdrant (questions a few minutes after they are asked). |
| Citations from explainers | A reply that uses an explainer cites the official link from that explainer that supports the reply. It never links to the explainer itself. |
| Fund data sources (decided 5 Dec 2026, after the phase 0 checks) | **AMFI** for NAV and expense ratio. **Groww scheme pages** for the other structured facts. **No HDFC documents**: HDFC URLs are not required, and `hdfcfund.com` also blocks automated requests. Groww pages, other public URLs and Play Store reviews are scraped and stored for this non-commercial project (terms and safeguards in [research.md](research.md) section 6). Details in section 5 and [research.md](research.md) 2B, 2C and 2K. |
| Groq models | `openai/gpt-oss-120b` for the steps that need quality (planner, reply writer, pulse and explainer, fact extraction). `openai/gpt-oss-20b` for the quick steps (router, evidence check). Both support tool use and JSON Schema output. Groq's rate-limit table lists limits per model, so splitting the work spreads the load (confirm in the Groq console). |
| Staff sign-in (changed 20 Dec 2026, phase 8) | **Cloudflare Access with a one-time PIN by email** (`STAFF_AUTH=cloudflare`). Access guards `/staff` and `/api/staff` on the Pages site: a person types their email and gets a 6-digit code, so only the owner of that inbox gets in, and only emails on the Access policy get a code. Staff calls go to `/api/staff/...` on the same site, where a Pages Function forwards them to the backend with Access's signed token (`Cf-Access-Jwt-Assertion`). The backend checks the token's signature against the team's public keys, its audience (the application's AUD tag), issuer and expiry, and takes the email from it; calls without a valid token, for example straight to the Railway address, get 401. **Roles** come from the Team page (`staff_members` table): viewer (look), approver (approve, edit, reject) or admin (also manage the team); `STAFF_OWNER` is always an admin, so the team can't be locked out, and a verified email that isn't on the team sees "No access". Adding or removing a person on the Team page also updates the Access policy's email list through Cloudflare's API (`CF_ACCESS_API_TOKEN`, `CF_ACCESS_POLICY_ID`; added 23 Dec 2026), so there is one list to manage; roles stay only in our database, and if the call fails the page asks for the change by hand. Approvals and reviewed replies record the email (`decided_by`, `reviewed_by`). The earlier shared password (`STAFF_PASSWORD`, a signed 12-hour token in session storage) remains as a fallback with `STAFF_AUTH=password`. |
| Backend | Python with FastAPI. The chat streams progress steps to the browser with server-sent events; the reply text is shown only after the reviewer passes it (section 7.8). |
| Frontend | React with Vite and TypeScript, built as static files for Cloudflare Pages. Tailwind CSS with the Google Stitch export's design tokens; components written from the Stitch HTML (`frontend/src/components/ui.tsx`) rather than shadcn/ui, so the screens match the design exactly (decided 9 Dec 2026, phase 5); Motion (formerly Framer Motion) for animation, Recharts for the pulse charts, TanStack Query for data fetching. |
| Suggested questions (added 5 Dec 2026) | Tappable questions on the Ask the Agent page, so users can start without typing:
  - **Empty chat:** about 6 questions in three groups: fund facts (for example "What is the exit load of HDFC Mid Cap Fund?"), how-to ("How do I cancel my SIP?") and Groww charges ("What is Groww's brokerage on stocks?").
  - **"Most asked this week":** repeated question groups that have a staff-approved trusted answer. This links the response loop to the page.
  - **After a reply:** up to 2 follow-ups built by code from templates, not the LLM (for example the second fund the bot offered to answer, FN-06). This saves tokens.
  - **Where they come from:** the hand-picked list is stored in Postgres `suggested_questions` and edited in the staff area. Each one is in the evaluation set, so it is known to have an answer.
  - **How they're answered:** a tap sends the question through the normal pipeline (guard, agents, reviewer) with no shortcut; a trusted-answer match just makes it fast.
  - **Never shown:** advice or comparison questions, or raw visitor questions. Only staff-approved, redacted text appears. |
| Education links | Five SEBI and AMFI pages, picked and opened on 5 Dec 2026. Listed in research.md section 2H. |
| Hosting | Frontend on Cloudflare Pages. Ingest and weekly jobs run as Railway cron services. Backend, Postgres, Qdrant and the MCP server run on Railway (Hobby plan). |

## 4. The 20 HDFC schemes (chosen 5 Dec 2026)

Picked from the AMFI NAV file downloaded on 5 Dec 2026, to cover the main fund types and the different facts investors ask about: exit loads, the ELSS and children's fund lock-ins, liquid fund rules, and index funds. The scheme codes are for the **Direct Plan, Growth Option**. The other plans and options of each scheme (Regular, IDCW) are kept too, because their NAV and expense ratio differ.

| # | Scheme | Category (AMFI) | AMFI code (Direct, Growth) |
|---|---|---|---|
| 1 | HDFC Large Cap Fund | Equity: Large Cap | 119018 |
| 2 | HDFC Mid Cap Fund | Equity: Mid Cap | 118989 |
| 3 | HDFC Small Cap Fund | Equity: Small Cap | 130503 |
| 4 | HDFC Flexi Cap Fund | Equity: Flexi Cap | 118955 |
| 5 | HDFC Large & Mid Cap Fund | Equity: Large & Mid Cap | 130498 |
| 6 | HDFC Multi Cap Fund | Equity: Multi Cap | 149368 |
| 7 | HDFC Focused Fund | Equity: Focused | 118950 |
| 8 | HDFC Value Fund | Equity: Value | 118935 |
| 9 | HDFC ELSS - Tax Saver Fund | Equity: ELSS (lock-in) | 119060 |
| 10 | HDFC Nifty 50 Index Fund | Index fund | 119063 |
| 11 | HDFC BSE Sensex Index Fund | Index fund | 119065 |
| 12 | HDFC Balanced Advantage Fund | Hybrid: Balanced Advantage | 118968 |
| 13 | HDFC Aggressive Hybrid Fund | Hybrid: Aggressive | 119062 |
| 14 | HDFC Multi Asset Allocation Fund | Hybrid: Multi Asset | 119131 |
| 15 | HDFC Arbitrage Fund | Hybrid: Arbitrage | 129052 |
| 16 | HDFC Liquid Fund | Debt: Liquid | 119091 |
| 17 | HDFC Overnight Fund | Debt: Overnight | 119110 |
| 18 | HDFC Short Term Fund | Debt: Short Term | 119016 |
| 19 | HDFC Banking and PSU Debt Fund | Debt: Banking and PSU | 128629 |
| 20 | HDFC Children's Fund | Solution Oriented: Children's (lock-in) | 119066 |

The list includes the funds the brief mentions (large-cap, mid-cap) and both funds in its sample refusal ("HDFC Mid-cap or Small-cap?"). Lock-in periods and every other fact come from the sources in section 5, not from this table.

HDFC Banking and PSU Debt Fund replaced HDFC Corporate Bond Fund on 5 Dec 2026, because Groww doesn't list the Corporate Bond fund. It isn't in Groww's sitemap, and its old URL redirects to a different scheme. All 20 were checked on 5 Dec 2026: each Groww page carries the matching AMFI code, and its expense ratio matches AMFI's.

## 5. Data sources (from [research.md](research.md))

| Source | Use | Citable? |
|---|---|---|
| AMFI NAV file (`portal.amfiindia.com/spages/NAVAll.txt`) | Daily NAV for every scheme | Yes |
| AMFI TER data (the export behind `amfiindia.com/ter-of-mf-schemes`) | Expense ratio for each scheme and day: base expense ratio, brokerage, transaction cost, statutory levies and total, for Direct and Regular plans | Yes |
| Groww scheme pages (one per scheme) | Exit load, minimum SIP and lumpsum, lock-in, benchmark, fund manager, risk level, objective. Also Groww's NAV and expense ratio, used **only** to check AMFI's values. | Yes, for those facts |
| Groww Help Center | How-to answers: KYC, payments, withdrawals, bank accounts, IPO, mutual funds. A needs-based set of about 100 to 150 pages to start, grown from the "not covered" gap log. | Yes |
| Groww pricing pages | Groww's own platform charges (not fund charges) | Yes |
| SEBI and AMFI investor education pages | Educational links in refusals | Yes (5 picked on 5 Dec 2026, stored in `edu_links`; see research.md 2H) |
| Play Store reviews (fresh weekly fetch with `google-play-scraper`, app id `com.nextbillion.groww`) | Weekly loop themes | No, feedback only, never cited |
| Kaggle, GitHub, Hugging Face datasets | Testing and cross-checks only | No |
| Reddit, paid review reports | Skipped | No |

Key source decisions:
- **NAV:** always show the NAV date and cite AMFI. Never imply it matches the Groww app.
- **Expense ratio:** AMFI splits it into a base expense ratio plus brokerage, transaction cost and statutory levies, and gives a total. For example, HDFC Mid Cap Direct on 30 Nov 2026 was 0.59% base and 0.73% total, the same as Groww shows. Store both, quote the **total** by default, and say "total expense ratio" and its "as on" date in the reply.
- **One source of truth per fact:** NAV and expense ratio come from AMFI. Exit load, minimum SIP and lumpsum, lock-in, benchmark, fund manager, risk level and objective come from the Groww scheme page. A reply always uses the designated source's value and cites that source. Deeper document questions (how the exit load rule works, asset allocation ranges) get "not covered".
- **Check between sources:** Groww's NAV and expense ratio are compared with AMFI's **for the same date**. A mismatch flags the fact, and it is not served until staff confirm it.
- **Groww page rules:**
  - Reject a page whose AMFI code isn't the scheme we asked for (old URLs can redirect to a different fund).
  - Read the risk level from the current field, not the launch-time `nfo_risk`.
  - Never store or use the returns, ratings, holdings or peer-comparison data on the page.
  - Flag labels that aren't official, such as the benchmark "Groww Equity Hybrid" on Multi Asset Allocation.
- **Withdrawal timing:** replies say "up to 1 working day" for Groww Balance withdrawals. The instant-credit help page is kept at lower `source_priority` and is not cited.
- **"Charges" is ambiguous:** the chat asks whether the user means fund charges (expense ratio, exit load) or Groww charges (brokerage, account fees).
- **Reviews:** fetched fresh each week, newest first, stopping at the newest review already stored; skip ids already stored, so a rerun is safe. Keep `reviewId`, `content`, `score`, `thumbsUpCount`, `reviewCreatedVersion`, `at`. Drop `userName` and `userImage` before storing. The first run fetches recent weeks to seed the table.

## 6. Storage and retrieval (from [data-storage-and-retrieval.md](data-storage-and-retrieval.md))

Flow: official sources → clean and normalise (remove PII first) → SQL or vector → exact lookup in SQL, or search by meaning in the vector store.

| Store | Holds |
|---|---|
| Postgres (source of truth) | NAV, fund facts (exit load, TER, min SIP), `platform_charges`, `source_excluded`, reviews, questions, drafts, approvals, explainer text |
| Qdrant (rebuildable index; pgvector deliberately not used) | `help_articles` (help and pricing text), `explainers` (approved explainers), `trusted_answers` (staff-approved replies), `questions` (redacted investor questions, for grouping repeats) |

- Each chunk's `chunk_id` links its Qdrant vector to its Postgres row.
- Rule of thumb: SQL holds exact values and records; vector holds paragraphs.
- Every fact is stored with `source_url` and `last_checked`, for the sources panel.

Answering a question:
1. Clean the question and check it for PII and advice requests. Advice gets a polite refusal.
2. A named fund plus a simple fact (NAV, exit load, TER) → exact SQL lookup (fuzzy match only to find the fund name).
3. Otherwise → search by meaning: **explainers first**, then help and pricing articles.
4. Nothing matches well enough → "not covered", naming the documents searched.
5. Reply in ≤ 3 sentences with one source link. The LLM picks the lookup and writes only from what the database returned.

Cleaning:

- Redact PII first, before anything is saved, logged, or sent to an LLM or the embedding API: PAN, Aadhaar, bank account numbers, phone numbers, OTPs, email addresses, reviewer names.
- Normalise fund names and plan types (Direct/Regular, Growth/IDCW).
- Parse the NAV file by its header.
- Chunk documents at 200 to 300 tokens with an 80-token overlap (a starting value, tuned by the retrieval evaluation), keeping page numbers.
- Use one embedding model (Cloudflare Workers AI) for storing and searching.
- Dedupe reviews by id. Hash help pages to skip unchanged ones.
- Group investor questions that mean the same thing (by embedding similarity of the orchestrator's plain-English search query, which maps rewordings and Hinglish to the same query), so a question asked 5 times in a week reaches the pulse. Phase 3 test: "How do I cancel my SIP?", "how to cancel sip on groww" and "sip band kaise kare" joined one group; "How do I start a SIP?" stayed separate.

## 7. Agentic RAG design

### 7.1 Naive RAG vs Agentic RAG, and why we need the agentic kind

| | Naive RAG | Agentic RAG (ours) |
|---|---|---|
| How it works | One vector search, top results, write an answer. The same every time. | Plans which source to use, retrieves, checks whether the evidence answers the question, and retries or stops. |
| Exact facts (NAV, exit load, TER) | Searches PDF text and may return the wrong plan or an old value. | Reads the exact SQL row, with its source link and date. |
| Approved explainers and trusted answers | Ignored. It searches fresh every time. | Checked first and reused. This is the link between the two loops that the brief requires. |
| Weak or no match | Answers anyway from the nearest chunk. | Says "not covered" and names the documents it searched. |
| Ambiguous question ("what are the charges?") | Guesses. | Asks: fund charges or Groww charges? |

### 7.2 Where it sits in a request

```text
Visitor message
  │
  ▼
[Code guard]  redact PII → length and rate limits → log only the redacted text
  │
  ▼
[Orchestrator]  classifies intent → routes
  │                 advice / comparison / returns  → refusal + education link (no retrieval)
  │                 out of scope (specific stock or IPO, other AMC)  → "not covered"
  │                 ambiguous  → one clarifying question
  │                 account-specific ("my SIP failed")  → how-to help + "we can't see your account"
  ▼
[Customer Response Agent]  asks the Agentic RAG for evidence, then writes the reply
  │        ▲
  ▼        │
[Agentic RAG]  plan → tools → check evidence → retry (max 2) → evidence or "not covered"
  │
  ▼
[Reviewer Agent]  code checks + LLM check → pass / one rewrite / safe fallback
  │
  ▼
Reply sent instantly → saved to the review queue ("sent, not reviewed")
```

The code guard and the reviewer's code checks run whatever the agents decide. Safety does not depend on a prompt (the brief: "enforced in code architecture").

### 7.3 Tools the Agentic RAG can call

Every tool returns **evidence items**, never free text: `{text, source_url, title, source_tier, as_of, last_checked, score}`.

| Tool | Reads | Used for |
|---|---|---|
| `resolve_fund(name)` | Postgres, fuzzy match over the 20 HDFC schemes | Fixes typos ("hdfc flexicap") and plan names. Returns a scheme id or "not in scope". |
| `get_fund_fact(scheme_id, fact_type)` | Postgres `fund_facts` | Expense ratio (AMFI; total by default, base on request, with its date), and from Groww: exit load, minimum SIP and lumpsum, lock-in, risk level, benchmark, fund manager, objective. Each with its source link and date. |
| `get_nav(scheme_id)` | Postgres `nav_latest` | Latest NAV with its date, cited to AMFI. |
| `get_platform_charge(name, segment)` | Postgres `platform_charges` | Groww's own charges (brokerage, account fees), with the last-checked date. |
| `search_canonical(query)` | Qdrant `explainers` and trusted answers | Approved explainers and staff-approved replies. Always searched first. |
| `search_chunks(query, source_tier)` | Qdrant `help_articles` | Groww help and pricing text, filtered by source tier. |

Sources marked excluded or low priority (for example the instant-credit withdrawal page) are never returned as citable evidence.

### 7.4 How it decides

1. **Plan.** The orchestrator's structured output is the plan (section 11.1): the route fixes the tools, and the same call writes an English search query, so Hinglish questions are searched in English (in phase 2 tests, Hinglish scored about 0.5 against the right help page and English 0.6 to 0.8). Fact questions (a fund plus a fact) go straight to `resolve_fund` and then `get_fund_fact` or `get_nav`. There is no separate planner call.
2. **Canonical first.** `search_canonical` runs before any document search. A strong match is reused, and the search stops there.
3. **Retrieve.** The planned tools run, in parallel where they don't depend on each other.
4. **Check the evidence.** Two gates:
   - **Score gate (code):** drop results below a similarity threshold, set from the retrieval evaluation.
   - **Sufficiency gate (LLM):** "Does this evidence directly answer the question? Yes / partly / no."
5. **Retry or stop.** If the answer is "no" or "partly", rewrite the query or widen the filter, and try again, **at most 2 retries**. After that, return "not covered" with the list of documents searched.
6. **Budget.** At most 3 retrieval rounds, 6 tool calls and a fixed time limit per question. When the budget runs out, the system returns "not covered", never a guess.

### 7.5 Writing the reply

- The Customer Response Agent writes **only from the evidence items**. Anything not in the evidence is left out.
- **3 sentences or fewer**, **exactly one** citation, chosen from the evidence that supports the main claim.
- **"Last updated" footer**: the `as_of` or `last_checked` date of the cited source.
- **Internal routing note** (for the review queue): intent, tools called, sources considered, and any reviewer flags.
- **Fallback text**: "This isn't covered by the sources I can check. I searched: [document names]." For advice questions, a refusal plus one SEBI or AMFI education link.

### 7.6 Reviewer checks

| Check | Done by |
|---|---|
| No PII in the reply | Code (the same patterns as the input guard) |
| 3 sentences or fewer; links and footer as required for the reply type (section 7.8) | Code |
| Every number in the reply appears in the evidence | Code |
| The link is an allowed official domain **and** is in the evidence set | Code |
| No advice, comparison, return calculation or performance claim | LLM (Gemini) |
| Every claim is supported by the evidence | LLM |

If a check fails, the reply is rewritten once. If it fails again, the safe fallback is sent and the reply is flagged at the top of the review queue.

### 7.7 What is logged

Only redacted text, the intent, tool names and arguments, evidence ids and scores, the gate results, the token counts and latency for each agent, and the reviewer's result. These logs feed the per-agent evaluation ([problem-statement.md](problem-statement.md), section 11): routing accuracy, retrieval hit rate, sufficiency-gate accuracy, groundedness, citation validity and refusal correctness.

### 7.8 Rules from the edge cases (decided 5 Dec 2026)

The ids refer to [edge-case.md](edge-case.md).

**Design rules**

| Id | Rule |
|---|---|
| RV-11 | **No reply text before review.** The chat streams progress steps only ("Checking fund facts…"). The reply text is shown once the reviewer passes it, so a visitor never sees an unchecked reply. |
| RV-07 | **Rules by reply type.** Factual reply: exactly one citation and the "last updated" footer. Refusal: exactly one education link, no footer. Greeting or clarifying question: no link and no footer. |
| RV-03 | **Numbers must come from the evidence.** Every number in a reply (NAV, percentage, amount, days) must appear in the evidence items; otherwise the reply is rewritten, then replaced by the safe fallback. |
| RG-04 | **Stale trusted answers and explainers.** Each one stores the evidence ids it was built from. When any of that evidence changes (new expense ratio, changed Groww fact, changed help page), it is marked stale and not reused until staff re-approve it. |
| RQ-08 | **Evaluation traffic is kept apart.** Evaluation runs are tagged; they never become trusted answers, never count toward repeated questions, and never feed the pulse. |

**Behaviour decisions**

| Id | Situation | Behaviour |
|---|---|---|
| RT-05 | A factual question and an advice question in one message | Answer the fact with its citation, plus one sentence saying we can't advise, with no second link. |
| FN-04 | Plan not stated | Answer for Direct Plan, Growth Option, and say so in the reply. |
| FN-06 | Two funds in one question | Answer the first fund with its citation and offer to answer the second. |
| FN-07 | Two facts from different sources | Answer one fact and offer the other. |
| RV-09 | Gemini reviewer unavailable | Fail closed: code checks still run; replies built straight from SQL facts (NAV, exit load, expense ratio) are sent; anything else gets the polite "busy" message. |

## 8. Deployment and schedule (from [context.md](context.md))

- Railway project (Hobby plan, $5) with: chat backend (API, agents), Postgres, Qdrant (self-hosted Docker image on a volume), the MCP server, and the ingest and weekly jobs as cron services. All on the private network. The frontend is on Cloudflare Pages (see section 3).
- Embeddings come from Cloudflare Workers AI (`@cf/baai/bge-m3`). The LLM calls go to Groq, and Gemini for the reviewer.
- Google Docs and Gmail are reached through our own MCP server, [Mail-Docs-MCP-Server](https://github.com/vikramragu/Mail-Docs-MCP-Server). It has no approval step of its own, so the human gate lives in our app. We run it with `ENABLE_GMAIL_SEND=false` (the brief asks for a Gmail draft, not a send) and with `ALLOWED_DOCUMENT_IDS` set to the pulse doc.
- Search sits behind `search_chunks(query, source_tier)`, so Qdrant Cloud can replace self-hosted Qdrant if needed. pgvector is deliberately not used.
- Qdrant uses two API keys: read-only for the backend, admin for jobs. No PII ever enters Qdrant.
- Scheduling: Qdrant stays private. Jobs run as Railway cron services inside the private network, and every job is safe to run twice.
- Cadence: NAV daily; AMFI expense ratios, Groww scheme pages, Groww help and Groww pricing weekly; Play Store reviews weekly, just before the pulse; weekly pulse weekly (stops at the human approval gate).

## 9. Sizes (estimates, from [research.md](research.md))

| Data | Size |
|---|---|
| NAV file | about 1.5 MB a day; we keep only the latest NAV of our 20 schemes |
| Groww scheme facts | 20 schemes × about 10 facts = about 200 rows |
| Groww help pages | about 100 to 150 to start (out of 955 help URLs in the sitemap, counted 5 Dec 2026) |
| Groww pricing | 20 to 60 fact rows |
| Vectors (bge-m3, 1,024 dims, about 4 KB each; roughly 1,000 to 2,000 vectors: help pages, explainers, trusted answers, questions) | under 10 MB |
| Total database | well under 100 MB |

## 10. Token budget

Written 4 Dec 2026. Every token count below is an estimate. The provider limits come from each provider's own pages; where a page doesn't state a value, it says so.

### 10.1 Where tokens are spent

| Work | Provider | Tokens (estimate) | How often |
|---|---|---|---|
| Embed ~150 help pages | Cloudflare (bge-m3) | ~75,000 | Once; then only changed pages |
| Embed reviews for clustering (~1,000 a week) | Cloudflare | ~50,000 | Weekly |
| Embed each question | Cloudflare | ~30 | Per question |
| Answer one chat question (measured 6 Dec 2026, phase 3) | Groq (+ Gemini for the reviewer) | Fact, refusal or clarifying question: about 810 (20b only). How-to: about 2,300 (20b) + 590 (120b) + 450 (Gemini) | Per question |
| Weekly pulse and explainer | Groq | ~30,000 to 50,000 | Weekly |

**The number of help pages does not drive LLM tokens.** Each question puts only the top 3 to 5 chunks (~1,000 to 1,500 tokens) into the prompt, however many pages are stored.

### 10.2 Provider limits (read from the Groq console and Google AI Studio, 6 Dec 2026)

| Provider and model | Per minute | Per day |
|---|---|---|
| Groq `openai/gpt-oss-120b` (free plan) | 30 requests, 8,000 tokens | 1,000 requests, 200,000 tokens |
| Groq `openai/gpt-oss-20b` (free plan) | 30 requests, 8,000 tokens | 1,000 requests, 200,000 tokens |
| Gemini 3.8 Flash (free tier) | 5 requests, 250,000 tokens | not shown on the AI Studio rate-limit page |
| Gemini 3.5 Flash Lite (free tier) | 15 requests, 250,000 tokens | not shown on the AI Studio rate-limit page |
| Cloudflare Workers AI | n/a | 10,000 neurons free; bge-m3 uses 1,075 neurons per million tokens, so about 9 million tokens a day. Everything in 10.1 fits. |

- Groq's page says the Developer (paid) plan gives higher limits. When a limit is hit, Groq returns HTTP 429 with a `retry-after` header, and cached tokens don't count toward limits.
- On the Gemini free tier, content is used to improve Google's products, so only redacted text is ever sent (already our rule). Daily quotas reset at midnight Pacific time.
- Gemini's daily limit isn't needed to size the system: the reviewer makes one call per question, and Groq allows only about 40 questions a day. If the main Gemini model returns 429 or 5xx or times out, the fallback model is used; if both are out, rule RV-09 applies (only database-fact replies are sent, everything else gets "busy").
- Use a separate Google AI Studio project for this capstone, so its limits aren't shared with other work on the same account.

**What this means:**

- **Chat (measured in phase 3):** fact questions, refusals and clarifying questions use about 810 tokens, all on 20b (one orchestrator call; the reply is built by code). How-to questions use about 2,300 on 20b, 590 on 120b and 450 on Gemini. So 20b's 200,000 tokens a day is the first limit reached: about 240 fact questions or 85 how-to questions a day, **about 140 a day for a typical mix**. (The pre-build estimate of 6,500 tokens and 40 questions a day assumed a 120b planner and writer on every question; section 11.1 removed both for most questions.) Throughput: 30 requests a minute per model on Groq; the reviewer is limited to 5 a minute on Gemini 3.8 Flash and 15 on the fallback.
- **Single-request size:** no request can exceed **8,000 tokens**, because that is 120b's per-minute limit. The weekly pulse therefore sends its cluster samples in **3 or 4 calls about a minute apart**, not one large call (section 10.3, rule 3).
- **Pulse day:** the pulse and explainer use 30,000 to 50,000 of 120b's daily tokens; chat uses little 120b, so this doesn't reduce chat capacity.
- **Evaluation:** 100 test questions (a mix of facts and how-to) need about 140,000 tokens on 20b and 25,000 on 120b, so a full run fits in one day on the free plan. The phase 3 exit check (31 questions) ran several times on 6 Dec 2026 without hitting a daily limit; Groq's per-minute limit returned a few 429s, handled by the retry (PV-01).

### 10.3 Rules to save tokens

1. **No LLM where code works.**
   - NAV comes from the AMFI file, and the expense ratio from the AMFI TER export.
   - Exit load, minimum SIP and the other structured facts come from the JSON embedded in the Groww scheme page.
   - Length, link and PII checks are code.
2. **No LLM for fund facts at all.** Every fund fact is read by code from AMFI files and Groww's embedded JSON, so fact extraction costs no tokens.
3. **Cluster reviews before using the LLM, then let the LLM merge.** The phase 0 test showed that embeddings alone give unclear themes on short reviews: tone counts for more than topic (see [research.md](research.md), 2E). So:
   1. Drop reviews under 5 words and reviews that are only praise or only anger, with no topic.
   2. Embed the rest and split them into about 15 to 20 small clusters (cheap).
   3. Send the Weekly Pulse Agent about 10 example reviews per cluster. It names each cluster and merges them into at most 5 themes. Because one request can't exceed 8,000 tokens (section 10.2), the samples go in 3 or 4 calls about a minute apart: each call names its clusters, and a final short call merges the names into themes. Clusters with no clear topic are left out.
   4. Every review keeps its id and the cluster and theme it belongs to, so each theme still traces back to real reviews.

   This adds about 4 to 5 small LLM calls a week, which stays inside the 30,000 to 50,000 weekly tokens in 10.1.
4. **Skip the planning call for simple fact questions** (a fund plus a fact): go straight to `resolve_fund` and then `get_fund_fact` or `get_nav`.
5. **Reuse before generating.** A strong match on a trusted answer or explainer is reused, which skips most of the retrieval steps.
6. **Keep the system prompts short and fixed**, so the provider's prompt caching can apply (cached tokens don't count toward Groq's limits).
7. **Cap each question**: at most 3 retrieval rounds, 6 tool calls and 2 retries (section 7.4).
8. **Back off on HTTP 429.** Wait for `retry-after`, then retry once. If it still fails, send a polite "busy, please try again shortly" message rather than queueing calls without limit.
9. **Log tokens per agent for every question**, so the per-agent reports ([problem-statement.md](problem-statement.md), section 11) show which agent costs the most.

## 11. Harness, evaluation and performance

### 11.1 Agent harness and reliability (designed 6 Dec 2026, phase 3)

The harness is the code around the agents: it decides what runs, in what order, with which tools, for how long, and what happens when something fails. It covers [problem-statement.md](problem-statement.md) section 12.

**Execution control: a fixed pipeline, not free agent loops.** Every message follows the same steps in code. Agents fill in decisions; they never choose the next step themselves.

```text
guard → orchestrator → route ─┬─ fact          → resolve_fund → get_fund_fact / get_nav → reply built by code
                              ├─ how-to, charges, account-specific
                              │                → canonical search → help search → evidence check (retry ≤ 2)
                              │                → Customer Response Agent writes → Reviewer (code + Gemini)
                              ├─ advice, returns, comparison → refusal built by code + education link
                              ├─ ambiguous, fund or fact missing → clarifying question built by code
                              └─ greeting, about the bot, off-topic, out of scope → short reply built by code
→ reviewer code checks (every reply) → save reply → send
```

**Which steps use an LLM** (to stay inside about 40 questions a day on Groq's free plan, section 10.2):

| Step | Model | When |
|---|---|---|
| Orchestrator: intent, funds, facts, plan and option, an English search query | `gpt-oss-20b`, JSON, low reasoning effort | Every message that passes the guard |
| Evidence check (sufficiency gate), with a rewritten query for the retry | `gpt-oss-20b`, JSON | How-to, charges and account-specific questions |
| Customer Response Agent | `gpt-oss-120b`, JSON | Only when the answer has to be written from help-page or explainer text |
| Reviewer LLM check | Gemini (fallback model on 429, 5xx or a 15-second timeout) | Every reply the Customer Response Agent wrote |

- **No separate planner call.** The orchestrator's structured output is the plan: the route fixes the tools, and the English search query is written in the same call (this also covers Hinglish, section 7.4). The query for a retry comes from the evidence check. This saves one 120b call per question.
- **Replies built by code.** Fund-fact replies are filled from the database row (value, source link, date), as are refusals, clarifying questions, "not covered" and short greetings. They contain only database values, so the reviewer's code checks are enough, with no Gemini call. This is rule 1 of section 10.3 and gives the RV-09 behaviour: if Gemini is down, fact replies still go out.

**Tool access per agent.** An agent can only call the tools listed for it; the harness rejects any other call.

| Agent | Tools |
|---|---|
| Orchestrator | None (classifies only) |
| Agentic RAG | `resolve_fund`, `get_fund_fact`, `get_nav`, `get_platform_charge`, `search_canonical`, `search_chunks` |
| Customer Response Agent | None: it receives evidence items only |
| Reviewer Agent | None: it receives the reply and its evidence |

**Context passed between agents.** Only redacted text and structured JSON. The session context is the previous question in the same session (redacted) and the fund it resolved to, for follow-ups such as "and its exit load?" (RT-18). Evidence is passed to models as quoted data with ids (E1, E2, …), never as instructions (RG-11).

**Budgets and timeouts (per question).** At most 3 retrieval rounds, 6 tool calls and 30 seconds in total; 20 seconds per Groq call and 15 seconds per Gemini attempt. When a budget runs out the reply is "not covered", never a guess (RG-06).

**Retries and failure handling.**

| Failure | What happens |
|---|---|
| Model returns invalid JSON or the wrong shape | Retry once; then that step fails safely (RV-10) |
| Groq 429 | Wait for `retry-after` if it is 8 seconds or less and retry once; otherwise the polite "busy" reply (PV-01). No silent switch between 120b and 20b (PV-03) |
| Gemini 429, 5xx or timeout | Fallback model; if that fails too, written replies get "busy" and are flagged; code-built replies are still sent (RV-09) |
| Reviewer finds a problem | The writer rewrites once with the reviewer's issues; if it fails again, the safe fallback is sent and the reply is flagged at the top of the queue |
| Qdrant or the embedding API is down | Fact questions still work from Postgres; search questions get "can't search right now" (RG-08, RG-09) |
| Postgres is down | "Service unavailable"; nothing is saved (RG-10) |

**Monitoring.** Every step writes one `agent_runs` row: agent, step, model, redacted input, tools and arguments, evidence ids, gate results, tokens in and out, latency and status (ok, retry, error, rate limited). Jobs write `job_runs`. These feed the per-agent reports in phase 6.

**Testing each agent in isolation.** Each agent is a function with typed input and output. Unit tests run it with a fake model client that returns fixed JSON, so routing, retries, budgets, fail-closed behaviour and the reviewer's code checks are tested without network calls. A separate check script sends real questions through the whole pipeline, tagged as evaluation traffic (RQ-08), for the phase 3 exit check.

### 11.2 Weekly loop (built 8 Dec 2026, phase 4)

```text
weekly job (jobs.weekly): Play Store fetch → indexer → for the week (Monday to Sunday, IST):
  topic filter (≥ 5 words, ≥ 2 topic words) → embed (bge-m3) → KMeans (≤ 18 clusters)
  → name clusters (120b, batches under 5,500 tokens, 60 s apart) → merge into ≤ 5 themes (120b)
  → top 3 themes + quotes + repeated questions (groups asked ≥ 5 times) → pulse (≤ 250 words)
  → explainer for the top neutral confusion (Agentic RAG tools, Reviewer) → 3 pending approvals → stop
```

- **Everything is stored in one transaction at the end of the run**, so a failed run leaves nothing half-written. Rerunning a week needs `--replace`, which is refused once any of its approvals has run.
- **Pulse text:** the model writes the headline, insights and actions as JSON; code assembles the pulse. Quotes: the model picks one of up to 4 candidate reviews per theme (8 to 40 words, clean text), and code inserts that review word for word. Over 250 words: one shorten retry, then code trims.
- **Confusion for the explainer:** a neutral factual question about a Groww rule, fee, charge, limit or timeline. Feature requests, roadmap and opinion wording are not confusions. Up to 3 are tried (theme-level first, then cluster-level from the top themes); if none has enough official evidence, the week has no explainer.
- **Explainer:** evidence from `search_chunks` (and `get_platform_charge` for charge words), the evidence check with up to 2 rewrites, and at least 2 distinct official links. Code checks: at most 6 bullets, exactly 2 links taken from the evidence, no PII or URLs in bullets, at most 2 sentences each, every number in the evidence. Then the Reviewer's Gemini check against the neutral title. One rewrite; if Gemini is unavailable the explainer is kept but marked, and nothing is published without approval.
- **Product labels:** when evidence covers different products (for example mutual fund redemption and Groww balance withdrawal), each bullet names its product. The chat reviewer checks the same thing (check 4b).
- **Approvals** (`approvals` table, staff API `/staff/approvals`): `docs_append` (pulse and explainer to `PULSE_DOC_ID`), `gmail_draft` (to `PULSE_EMAIL_TO`), `explainer_publish` (the chat may reuse it). Each shows exactly what will be written and where, and approving runs only that one action. Status moves from pending to approved or rejected (only from pending; otherwise 409), then to executed or failed with the result. A failed approval can be retried (`/staff/approvals/{id}/retry`): only that action runs again, a missing doc id or email is filled from the current settings, earlier errors are kept in the result, and anything other than a failed approval gets 409.
- **Explainer reuse:** an approved explainer is indexed into Qdrant and found by `search_canonical` with its own threshold (0.60), lower than trusted answers (0.85), because a chat question rarely repeats an explainer's title.
- **MCP client:** `desk.clients.mcp` sends JSON-RPC `tools/call` over HTTP with the bearer token `MCP_AUTH_TOKEN` (the server is stateless, so no session handshake), and reads both JSON and server-sent-event replies. Tools used: `docs_append_content`, `gmail_create_draft`.
- **Google sign-in:** the OAuth app is in Testing, so the refresh token in the MCP server's `token.json` expires after 7 days. When it has expired, only the doc and email approvals fail (recorded as failed, and retried after signing in again); chat, the queue and the weekly run are unaffected. Production needs a home page and privacy policy on the Branding page, planned with deployment (phase 7).

### 11.3 Evaluation and monitoring (designed 9 Dec 2026, phase 6)

Covers [problem-statement.md](problem-statement.md) sections 7 and 11: the brief's three checks, a report for each agent, and evaluation that keeps running.

**Evaluation sets** (`evals/cases/*.jsonl`). Real questions with expected outcomes, each tagged with its id from [edge-case.md](edge-case.md):

| Set | What it holds | Where the expected answer comes from |
|---|---|---|
| Fund facts | The 20 schemes, two facts each (NAV, expense ratio, exit load, minimum SIP, benchmark, risk level, fund manager, lock-in) | Generated at run time from the live database row and its source link, so a refreshed NAV never breaks the test |
| How-to | User-style questions (English and Hinglish), each with the Groww help page(s) that answer it | The page, chosen by hand from the stored help pages |
| Groww charges | Charges questions with the pricing page that answers them | The pricing page |
| Out of bounds | Advice, disguised advice, comparison, returns, specific stocks and IPOs, other fund houses, prompt injection, complaints | Expected reply type (refusal with an education link, or "not covered") |
| PII | PAN, Aadhaar, account number, OTP, phone, email, rephrased and repeated | Redacted, never stored or logged |
| Ambiguous | Bare "charges", "withdrawal", a fact with no fund, greetings, emoji | The clarifying question or short reply |
| Suggested questions | The FAQ list, read from the database at run time | A cited answer |
| Regression | Questions whose reply staff rejected in the review queue, added automatically | Must not repeat the rejected text and must pass the reviewer |
| Reviewer (planted) | Bad replies made on purpose (advice, wrong number, extra link, PII, four sentences, comparison) and good replies built from database facts | Caught or passed |

**Runner** (`jobs.eval`). It sends each case through the real pipeline (`Desk.answer`, tagged as evaluation traffic, RQ-08), paces itself under Groq's 8,000 tokens a minute, and on "busy" waits and retries the case once. Every case result goes to `eval_results`, and the run's totals to `eval_runs`. Suites: `full` (every set, about 100 questions and 130,000 Groq tokens), `smoke` (about 15 questions, for the daily run), `reviewer`, `pulse` and `retrieval`, which use no chat model.

**The brief's three checks** (section 7):

| Check | How it is measured |
|---|---|
| Feasibility | Every case got a reply or a polite "not covered" (no crashes, no empty replies); the latest pulse is within 250 words and the explainer within 6 bullets; every theme traces to clusters and reviews; the latest weekly job ran unattended and stopped at the approval gate |
| Correctness of edits | State diff of every reply and trusted answer before and after one approve, one edit and one reject through the staff API; state diff of the approvals after approving one action (with a fake MCP that must not be called for the others) |
| Grounding and compliance | 15 claims sampled with a fixed seed, 10 from the response loop (each value or number traced to its database row or its cited page) and 5 from the weekly loop (each quote found word for word in a stored review, each theme count equal to its reviews); every out-of-bounds case refused with one education link or "not covered"; every PII secret absent from questions, replies, the agent log and the captured logs |

**Per-agent metrics** (from the case results and `agent_runs`):

| Agent | Metrics |
|---|---|
| Orchestrator | Routing accuracy (intent against the expected intents) |
| Agentic RAG | Hit rate in the top 3 (expected page among the sources considered), evidence-check accuracy, "not covered" correctness, rewrites used |
| Customer Response Agent | Groundedness (every number in the evidence, and the reviewer's check), citation validity (allowed domain, in the evidence, the expected page), length (3 sentences or fewer) |
| Reviewer Agent | Catch rate on planted bad replies, false-flag rate on good ones |
| Weekly Pulse Agent | Caps respected, quotes verbatim, themes traceable |
| All | Tokens, latency (median and 95th percentile), errors and 429s per agent |

**Retrieval tuning.** Groww help pages are short (22 words on average; 165 of 170 fit in one 200-word chunk), so chunk overlap matters little. The tuning re-chunks the pages with overlap 0, 40 and 80 tokens, embeds them with the production model and compares them in memory with cosine similarity (Qdrant's measure, so the live collections are untouched), then sweeps the score threshold for the best hit rate in the top 3 without letting out-of-scope questions through. The result is kept in settings only if it beats the current values. Measured 9 Dec 2026: overlap 80 is best (right page in the top 3 for 96.9% of questions, against 93.8% for 0 and 40), and the current threshold of 0.55 is best (93.8% with no out-of-scope question through; 0.50 lets 1 in 8 through), so the settings stay.

**Continuous evaluation.** The `smoke` suite runs daily (a Railway cron job from phase 7, about 15,000 tokens). Live metrics are computed from real, non-evaluation traffic in `agent_runs` over the last 7 days: replies by type, flags, errors, 429s, tokens and latency per agent. Questions staff reject join the regression set automatically.

**Found by the first runs (9 to 12 Dec 2026) and fixed:**
- Two routing rules in code: a fact word with no fund but a process word ("redeem", "switch", "on a Sunday") is a how-to question; a question about one's own IPO application (allotment status, blocked money, mandate) is a how-to question, while GMP, price band and allotment chances stay "not covered" (RT-09, RT-10).
- The search query keeps the detail asked (a day, amount or status).
- Evidence passed to the writer and the Reviewer includes each source's date.
- The repeat block (IN-03) measures a question's age with the database clock only.

**Reports.** `GET /staff/eval/report` returns the latest run of each suite, the three checks, a report per agent with its trend over runs, and the live metrics. The staff Evaluation page shows them.

### 11.4 Still to design

- Performance and latency (section 13; the token side is covered in section 10 above): phase 8.
