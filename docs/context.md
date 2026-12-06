# context.md: Qdrant on Railway (deployment context for the Investment Support Desk)

Extra context for the problem-statement session. Covers only the Railway and Qdrant decision, not the data pipeline or cleaning.
Written 2 Dec 2026. Railway and Qdrant details come from public docs and template pages found by search. They are **not verified in a live Railway console**, so confirm prices and limits before relying on them.

---

## 1. Decision

- The vector store is **Qdrant, self-hosted from its Docker image, on Railway**. Current plan: Railway Hobby ($5, which includes $5 of usage). See section 6 on whether that is enough.
- Postgres also runs on Railway, and keeps all exact data and records.
- Embeddings come from **Cloudflare Workers AI** (a hosted API), model `@cf/baai/bge-m3`. No embedding model runs on Railway.
- LLM calls go to the **Groq API**. The reviewer agent uses **Google Gemini Flash**, `gemini-3.8-flash` (decided 5 Dec 2026).
- The frontend is hosted on **Cloudflare Pages**, not Railway. The jobs run as **Railway cron services** (decided 4 Dec 2026). Qdrant holds only vectors and text for document chunks, help articles, explainers, trusted answers and redacted questions.
- Search sits behind one interface, `search_chunks(query, scheme_id, source_tier)`. That keeps Qdrant Cloud (free tier) available as a drop-in replacement if self-hosting causes trouble. **pgvector is not used (decided 4 Dec 2026): all vector search goes through Qdrant.**

---

## 2. Services on Railway

| Service | Role | Talks to |
|---|---|---|
| Chat backend (Python, FastAPI; API and agents) | Answers chat, runs the response loop | Postgres, Qdrant (read-only key), Cloudflare Workers AI (embeddings) |
| Postgres | Exact facts, records, reviews, questions, drafts, approvals | Backend, jobs |
| Qdrant | Vector search over chunks, help articles, explainers, redacted questions and trusted answers | Backend (read), jobs (write) |
| Ingest and weekly jobs | Fetch, clean, index, weekly pulse | Postgres, Qdrant (admin key) |
| Frontend (on Cloudflare Pages, not Railway) | Chat screen, queue, pulse, sources, approval, flagged facts, gap log | Backend, over the backend's public HTTPS address. The backend allows only the frontend's domain (CORS), and staff sign-in must work across the two domains. |
| MCP server ([Mail-Docs-MCP-Server](https://github.com/vikramragu/Mail-Docs-MCP-Server)) | Writes to Google Docs, creates Gmail drafts, only after approval | Backend; needs a volume for its Google token file |

Everything in one Railway project, talking over the private network.

---

## 3. Qdrant setup

- **Image:** official `qdrant/qdrant` (pin a version).
- **Ports:** 6333 for REST and the web dashboard, 6334 for gRPC.
- **Storage:** a Railway volume mounted at `/qdrant/storage`, so collections and snapshots survive redeploys.
- **Health check:** `/readyz`.
- **Keys (environment variables):** `QDRANT__SERVICE__API_KEY` (admin, read and write) and `QDRANT__SERVICE__READ_ONLY_API_KEY` (query only). Clients send the key in the `api-key` header.
- **Private address pattern:** `http://${{Qdrant.RAILWAY_PRIVATE_DOMAIN}}:6333`.
- **Ready-made Railway templates exist** for this (several community versions). Either use one or write your own Dockerfile and attach a volume.
- **Local development:** `docker run -p 6333:6333 qdrant/qdrant`, the same image as production.

### Collections (suggested)

| Collection | Content |
|---|---|
| `help_articles` | Groww help article text and snippets, plus Groww pricing page text (the charge amounts themselves live in Postgres `platform_charges`) |
| `explainers` | Approved canonical explainers |
| `trusted_answers` | Chat replies approved or edited by staff in the review queue, with the redacted question they answer |
| `questions` | Redacted investor questions, used to group repeats (5 a week reaches the pulse) |

Writes to `trusted_answers` and `questions` follow the same rule as explainers: the backend saves the record in Postgres, and a short-interval job with the admin key embeds it and adds it to Qdrant. A new question becomes searchable a few minutes after it is asked, which is fine because grouping for the pulse is weekly.

- Vector size and distance depend on the embedding model. With `bge-m3` that is 1,024 dimensions (from BAAI's model card; Cloudflare's page doesn't state it, so confirm with one test call) and cosine distance. Store the model name and size, and never mix models in one collection.
- Payload on every point: `chunk_id`, `scheme_id`, `source_tier`, `source_url`, `page_no`, `as_of`.
- Add payload indexes on the fields you filter by (`scheme_id`, `source_tier`).
- `chunk_id` links each point to its Postgres row. **Postgres is the source of truth. Qdrant is a rebuildable index.**

---

## 4. Security

1. **Always set the API key.** Self-hosted Qdrant has no authentication by default.
2. **Two keys.** Chat backend uses the read-only key. Ingest jobs use the admin key.
3. **Private network first.** No public domain for Qdrant unless a job outside Railway needs to write to it.
4. **Secrets** live in Railway variables and GitHub encrypted secrets only, never in the repo or logs. Rotate after sharing a screen or demo.
5. **Low data risk.** Qdrant holds public documents, approved explainers, trusted answers, and investor questions **only after redaction**. No reviews and no PII. The risk is deletion or abuse, not leakage.
6. **No PII ever enters Qdrant**, in payloads or text. Questions and answers are redacted before they are saved anywhere, so only redacted text can reach Qdrant.

---

## 5. Scheduler and GitHub Actions

Problem: GitHub's runners cannot reach Railway's private network, so a scheduled Action cannot write to a private Qdrant.

**Decided (4 Dec 2026): Option A, with the jobs as Railway cron services.**

**Option A (chosen): keep Qdrant private, run jobs on Railway**
- Qdrant has no public domain.
- A scheduled GitHub Action makes one HTTPS call to the backend (for example `POST /jobs/ingest`) with a secret bearer token. Or use Railway's own scheduler and keep GitHub Actions for tests and deploy checks.
- The job runs inside Railway and reaches Qdrant over the private network with the admin key.
- The job endpoint needs a token, returns quickly and runs in the background, and must be safe to run twice.

**Option B: public Qdrant domain**
- Railway serves Qdrant on a public HTTPS domain with the `api-key` header.
- The Action writes to Qdrant directly using the admin key from GitHub secrets.
- Simpler, but the database is on the internet behind only the key, and the dashboard is reachable too. IP allowlisting is impractical because GitHub runner addresses change.

**Jobs and cadence (from the earlier discussion):** NAV daily; AMFI expense ratios, Groww scheme pages, Groww help and Groww pricing pages weekly; weekly pulse weekly (stops at the human approval gate).

---

## 6. Cost and plan notes (verify in the console)

- Railway plans seen: Free $0, Hobby $5 (includes $5 of usage), Pro $20.
- Resource rates seen: about $10 per GB of RAM per month, about $20 per vCPU per month, $0.05 per GB egress. Volume storage was listed at $0.15 but the unit was cut off in the excerpt.
- Free plan: 1 vCPU, 0.5 GB RAM, 0.5 GB volume, $1 of usage a month, services sleep when idle, and the pricing table appears to cap it at 3 services per project. That is not enough for backend, Postgres, Qdrant, jobs and frontend.
- Qdrant's real memory use with this data is **unmeasured**. The data is small (tens of MB of vectors). Run it for a week and read the usage page.
- Qdrant on a volume is single-node: no replicas, and a redeploy causes a short interruption.

---

## 7. Fallbacks

| Option | When to use it |
|---|---|
| Qdrant Cloud free tier | If self-hosting costs too much or breaks. 0.5 vCPU, 1 GB RAM, 4 GB disk, no credit card. One third-party source says free clusters pause after 7 days of inactivity. |

This works because search goes through `search_chunks`. pgvector is deliberately not a fallback: Qdrant is the chosen vector store.

---

## 8. Open items

- [x] Decide the Railway plan. (Hobby, $5.)
- [ ] Check the real monthly cost after a week, against the $5 included usage.
- [ ] Choose a Qdrant template or write a Dockerfile, and pin the version.
- [x] Choose Option A or B for scheduling. (Option A, jobs as Railway cron services.)
- [ ] Test whether AMFI and Groww accept requests from Railway servers (the jobs run there; GitHub runners are not used for jobs). HDFC is not used (not required).
- [ ] Measure Qdrant's memory and disk use with the real data.
- [x] Confirm the embedding model. (`@cf/baai/bge-m3`.)
- [ ] Confirm its vector size with one test call (expected 1,024) before creating the Qdrant collections.
- [ ] Check that Groww's help and pricing pages accept requests from Railway servers (the scraper runs there under Option A).

---

## 9. Sources

- Railway pricing: https://docs.railway.com/pricing and https://docs.railway.com/pricing/plans
- Railway pricing FAQ: https://docs.railway.com/reference/pricing/faqs
- Railway plan limits: https://docs.railway.com/reference/pricing/plans
- Qdrant on Railway templates: https://railway.com/deploy/qdrant-3 and https://railway.com/deploy/qdrant-vector-search
- Qdrant on Railway, private networking example: https://railway.com/deploy/self-hosted-qdrant-example
- Qdrant Cloud pricing and free tier: https://qdrant.tech/pricing/
