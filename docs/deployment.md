# deployment.md: Running the Investment Support Desk on Railway and Cloudflare Pages

Phase 7 of [implementation-plan.md](implementation-plan.md). How the services fit together is in [architecture.md](architecture.md) section 8 and [context.md](context.md). Written 12 Dec 2026.

Secrets go only into Railway's and Cloudflare's variable settings, never into the repo or a chat.

## What runs where

| Service | Where | Built from | Start command | Network |
|---|---|---|---|---|
| `backend` | Railway | This repo (`Dockerfile`) | The image's default: migrations, then the API | **Public domain** (the frontend calls it) |
| `Postgres` | Railway | Railway's Postgres database (version 18; the local 17 dump restores into it) | — | Private only (the data was copied in through an SSH tunnel) |
| `qdrant` | Railway | Docker image `qdrant/qdrant:v1.20.3`, volume at `/qdrant/storage` | Image default | **Private only** (no public domain) |
| `mcp-server` | Railway | The `vikramragu/Mail-Docs-MCP-Server` repo | See below | Private only |
| `jobs-indexer` | Railway cron, every 5 minutes (`*/5 * * * *`) | This repo (`Dockerfile`) | `python -m jobs.scheduled indexer` | Private only |
| `jobs-daily` | Railway cron, daily 01:30 UTC = 07:00 IST (`30 1 * * *`) | This repo | `python -m jobs.scheduled daily` | Private only |
| `jobs-weekly` | Railway cron, Mondays 00:30 UTC = 06:00 IST (`30 0 * * 1`) | This repo | `python -m jobs.scheduled weekly` | Private only |
| `frontend` | Cloudflare Pages | This repo, root `frontend/` | `npm run build`, output `dist` | Public |

The jobs groups: `indexer` adds new questions, trusted answers and explainers to Qdrant (and on a fresh Qdrant first rebuilds every collection from Postgres); `daily` loads AMFI NAVs and runs the smoke evaluation; `weekly` refreshes expense ratios, Groww facts, pricing and help pages, then fetches Play Store reviews and builds the pulse, stopping at the approval gate.

## Variables

Set these in each Railway service. `${{Postgres.DATABASE_URL}}` is Railway's reference syntax: it copies the value from the `Postgres` service. New values for every secret (don't reuse the local ones).

| Variable | backend | jobs-* | qdrant | mcp-server |
|---|---|---|---|---|
| `DATABASE_URL` = `${{Postgres.DATABASE_URL}}` | ✓ | ✓ | | |
| `QDRANT_URL` = `http://qdrant.railway.internal:6333` | ✓ | ✓ | | |
| `QDRANT_READ_ONLY_API_KEY` (new random) | ✓ | ✓ | as `QDRANT__SERVICE__READ_ONLY_API_KEY` | |
| `QDRANT_API_KEY` (new random, admin) | | ✓ | as `QDRANT__SERVICE__API_KEY` | |
| `QDRANT__SERVICE__HOST` = `::` | | | ✓ | |
| `GROQ_API_KEY`, `GEMINI_API_KEY`, `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` | ✓ | ✓ | | |
| `STAFF_PASSWORD` (a real one), `STAFF_TOKEN_SECRET` (new, 64 random characters) | ✓ | ✓ (the evaluation's edit check signs in) | | |
| `CHAT_PUBLIC` = `true` | ✓ | | | |
| `CORS_ORIGINS` = `["https://<your project>.pages.dev"]` | ✓ | | | |
| `MCP_URL` = `http://mcp-server.railway.internal:8080/mcp` | ✓ | | | |
| `MCP_AUTH_TOKEN` (new random) | ✓ | | ✓ | ✓ |
| `PULSE_DOC_ID`, `PULSE_EMAIL_TO` | ✓ | ✓ | | ✓ as `ALLOWED_DOCUMENT_IDS` = the doc id |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` (from the MCP server's own `.env`) | | | | ✓ |
| `GOOGLE_TOKEN_JSON` (the whole content of your `token.json` after `npm run auth`) | | | | ✓ |
| `GOOGLE_TOKEN_PATH` = `/tmp/google/token.json` | | | | ✓ |
| `MCP_TRANSPORT` = `http`, `MCP_HTTP_HOST` = `::`, `MCP_HTTP_PORT` = `8080`, `ENABLE_GMAIL_SEND` = `false` | | | | ✓ |

The `mcp-server` start command writes the Google sign-in from the variable to a file, then starts the server:

```
sh -c 'mkdir -p /tmp/google && printf "%s" "$GOOGLE_TOKEN_JSON" > /tmp/google/token.json && npm start'
```

While the Google OAuth app is in Testing, the sign-in expires after 7 days: run `ENABLE_GMAIL_SEND=false npm run auth` in the MCP server folder on your Mac, paste the new `token.json` content into `GOOGLE_TOKEN_JSON`, and Railway restarts the service.

## Order of setup

Put every service in the **same region**, close to the users: Southeast Asia (Singapore) for investors in India.

1. **Railway project:** add `Postgres` (Railway's Postgres, keep its name) and `qdrant` (Docker image, volume, its two keys and host). Generate the random secrets.
2. **Copy the database through an SSH tunnel** (Postgres never gets a public address): install the Railway CLI and `libpq` (`brew install railway libpq`), `railway login`, `railway link`, register your public SSH key (`railway ssh keys add --key ~/.ssh/<key>.pub`), then open the tunnel with `railway connect Postgres --tunnel-only --port 55432`. Dump the local database with `pg_dump -Fc --no-owner --no-privileges`, restore it with `pg_restore --no-owner --no-privileges -d <tunnel URL>`, compare row counts, and close the tunnel (Ctrl+C). Done 14 Dec 2026: every table matched. (`scripts/copy_database.sh` does the same through a temporary public TCP proxy instead, if a tunnel isn't possible.)
3. **Backend:** deploy from this repo; it runs the migrations and starts. Generate its public domain.
4. **Jobs:** three cron services from this repo with the start commands and schedules above. Within 5 minutes `jobs-indexer` rebuilds Qdrant from the copied database.
5. **MCP server:** deploy from its repo with the variables and start command above.
6. **Cloudflare Pages:** connect this repo, root directory `frontend`, build `npm run build`, output `dist`, variable `VITE_API_URL` = the backend's public address. Then set the backend's `CORS_ORIGINS` to the Pages address.
7. **Checks** (the phase 7 exit check): see the next section.

## Checks after deploying

- `https://<backend>/health` returns `{"postgres": "ok", "qdrant": "ok"}`.
- Qdrant is not reachable from the internet (no public domain; a request to it from outside fails).
- The chat answers a fund fact and a how-to question on the live site; the staff area needs the password.
- Rate limits use the visitor's real address: a request with a made-up `X-Forwarded-For` is still limited.
- The weekly loop: run `jobs-weekly` once, approve the Doc and Gmail items, and check the Doc and the draft.
- The Evaluation page shows the daily smoke run after its first scheduled run.
