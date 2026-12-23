# deployment.md: Running the Investment Support Desk on Railway and Cloudflare Pages

Phase 7 of [implementation-plan.md](implementation-plan.md). How the services fit together is in [architecture.md](architecture.md) section 8 and [context.md](context.md). Written 12 Dec 2026.

Secrets go only into Railway's and Cloudflare's variable settings, never into the repo or a chat.

## What runs where

| Service | Where | Built from | Start command | Network |
|---|---|---|---|---|
| `backend` | Railway | This repo (`Dockerfile`) | The image's default: migrations, then the API | **Public domain** (the frontend calls it) |
| `Postgres` | Railway | Railway's Postgres database (version 18; the local 17 dump restores into it) | — | Private only (the data was copied in through an SSH tunnel) |
| `qdrant` | Railway | Docker image `qdrant/qdrant:v1.20.3`, volume at `/qdrant/storage` | Image default | **Private only** (no public domain) |
| `mcp-server` | Railway | The `vikramragu/Mail-Docs-MCP-Server` repo (Railway builds it with `npm run build`) | The default, `npm start` | Private only |
| `jobs-indexer` | Railway cron, every 10 hours (`0 */10 * * *`, at 00:00, 10:00 and 20:00 UTC) while the site is idle; every 15 minutes (`*/15 * * * *`) before a demo | This repo (`Dockerfile`) | `python -m jobs.scheduled indexer` | Private only |
| `jobs-weekly` | Railway cron, Mondays 00:30 UTC = 06:00 IST (`30 0 * * 1`) | This repo | `python -m jobs.scheduled weekly` | Private only |
| `frontend` | Cloudflare Pages | This repo, root `frontend/`; `frontend/functions/` is the staff pass-through | `npm run build`, output `dist` | Public; `/staff` and `/api/staff` behind Cloudflare Access |

The jobs groups: `indexer` adds new questions, trusted answers and explainers to Qdrant (and on a fresh Qdrant first rebuilds every collection from Postgres); `weekly` refreshes expense ratios, Groww facts, pricing and help pages, then fetches Play Store reviews and builds the pulse, stopping at the approval gate. There is no daily service on Railway (decided 17 Dec 2026, to keep running costs down): NAVs stay as copied, and the `daily` group (AMFI NAVs and the smoke evaluation) is run by hand when needed.

## Variables

Set these in each Railway service. `${{Postgres.DATABASE_URL}}` is Railway's reference syntax: it copies the value from the `Postgres` service. New values for every secret (don't reuse the local ones).

| Variable | backend | jobs-* | qdrant | mcp-server |
|---|---|---|---|---|
| `DATABASE_URL` = `${{Postgres.DATABASE_URL}}` | ✓ | ✓ | | |
| `QDRANT_URL` = `http://qdrant.railway.internal:6333` | ✓ | ✓ | | |
| `QDRANT_READ_ONLY_API_KEY` (new random) | ✓ | weekly only, as `${{Capstone-backend.QDRANT_READ_ONLY_API_KEY}}` (the explainer step searches with it) | as `QDRANT__SERVICE__READ_ONLY_API_KEY` | |
| `QDRANT_API_KEY` (new random, admin) | | ✓ as `${{qdrant.QDRANT__SERVICE__API_KEY}}` | as `QDRANT__SERVICE__API_KEY` | |
| `QDRANT__SERVICE__HOST` = `::` | | | ✓ | |
| `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` | ✓ | ✓ as `${{Capstone-backend.…}}` | | |
| `GROQ_API_KEY`, `GEMINI_API_KEY` | ✓ | weekly only, as `${{Capstone-backend.…}}` | | |
| `GEMINI_MODEL` = `gemini-3.5-flash-lite` | ✓ | weekly only, as `${{Capstone-backend.GEMINI_MODEL}}` | | |
| `STAFF_AUTH` = `cloudflare`, `CF_ACCESS_TEAM_DOMAIN` = `https://<team>.cloudflareaccess.com`, `CF_ACCESS_AUD` = the Access application's AUD tag, `STAFF_OWNER` = the owner's email | ✓ | | | |
| `STAFF_PASSWORD` (a real one), `STAFF_TOKEN_SECRET` (new, 64 random characters): only used with `STAFF_AUTH=password`, the fallback | ✓ | | | |
| `CHAT_MAX_CONCURRENT` (optional, default 4) | ✓ | | | |
| `CHAT_PUBLIC` = `true` | ✓ | | | |
| `CORS_ORIGINS` = `["https://<your project>.pages.dev"]` | ✓ | | | |
| `MCP_URL` = `http://mcp-server.railway.internal:8080/mcp` | ✓ | | | |
| `MCP_AUTH_TOKEN` (new random) | ✓ | | | ✓ as `${{Capstone-backend.MCP_AUTH_TOKEN}}` |
| `PULSE_DOC_ID`, `PULSE_EMAIL_TO` | ✓ | weekly only | | `ALLOWED_DOCUMENT_IDS` = `${{Capstone-backend.PULSE_DOC_ID}}` |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` (from the MCP server's own `.env`) | | | | ✓ |
| `GOOGLE_TOKEN_JSON_B64` (your `token.json` after `npm run auth`, base64-encoded) | | | | ✓ |
| `GOOGLE_TOKEN_PATH` = `/tmp/google/token.json` | | | | ✓ |
| `MCP_TRANSPORT` = `http`, `MCP_HTTP_HOST` = `::`, `MCP_HTTP_PORT` = `8080`, `ENABLE_GMAIL_SEND` = `false` | | | | ✓ |

The MCP server writes the Google sign-in from `GOOGLE_TOKEN_JSON_B64` to `GOOGLE_TOKEN_PATH` when it starts, so it needs no custom start command. Encode the token on your Mac with `base64 -i <path to token.json> | pbcopy` and paste it into the variable. The backend calls it without an `Origin` header, so `MCP_ALLOWED_ORIGINS` isn't needed while it has no public domain.

While the Google OAuth app is in Testing, the sign-in expires after 7 days: run `ENABLE_GMAIL_SEND=false npm run auth` in the MCP server folder on your Mac, encode the new `token.json` the same way, paste it into `GOOGLE_TOKEN_JSON_B64`, and deploy.

## Order of setup

Put every service in the **same region**, close to the users: Southeast Asia (Singapore) for investors in India.

1. **Railway project:** add `Postgres` (Railway's Postgres, keep its name) and `qdrant` (Docker image, volume, its two keys and host). Generate the random secrets.
2. **Copy the database through an SSH tunnel** (Postgres never gets a public address): install the Railway CLI and `libpq` (`brew install railway libpq`), `railway login`, `railway link`, register your public SSH key (`railway ssh keys add --key ~/.ssh/<key>.pub`), then open the tunnel with `railway connect Postgres --tunnel-only --port 55432`. Dump the local database with `pg_dump -Fc --no-owner --no-privileges`, restore it with `pg_restore --no-owner --no-privileges -d <tunnel URL>`, compare row counts, and close the tunnel (Ctrl+C). Done 14 Dec 2026: every table matched. (`scripts/copy_database.sh` does the same through a temporary public TCP proxy instead, if a tunnel isn't possible.)
3. **Backend:** deploy from this repo; it runs the migrations and starts. Generate its public domain.
4. **Jobs:** three cron services from this repo with the start commands and schedules above. On its first run `jobs-indexer` rebuilds Qdrant from the copied database (set it to `*/5 * * * *` until that first run, then to the idle schedule).
5. **MCP server:** deploy from its repo with the variables and start command above.
6. **Cloudflare Pages:** connect this repo, root directory `frontend`, build `npm run build`, output `dist`, variables `VITE_API_URL` = the backend's public address, `NODE_VERSION` = `22`, `VITE_STAFF_AUTH` = `cloudflare` and `BACKEND_URL` = the backend's public address (for the staff pass-through). Then set the backend's `CORS_ORIGINS` to the Pages address.
7. **Staff sign-in (Cloudflare Access):** see the section below. Set `STAFF_OWNER` on the backend before switching `STAFF_AUTH` to `cloudflare`.
8. **Checks** (the phase 7 exit check): see the checks section.

## Checks after deploying

- `https://<backend>/health` returns `{"postgres": "ok", "qdrant": "ok"}`.
- Qdrant is not reachable from the internet (no public domain; a request to it from outside fails).
- The chat answers a fund fact and a how-to question on the live site; the staff area needs an email sign-in, and a call straight to the backend without Access's token gets 401.
- Rate limits use the visitor's real address: a request with a made-up `X-Forwarded-For` is still limited.
- The weekly loop: click **Run now** on `jobs-weekly` (Cron Runs tab), approve the Doc and Gmail items, and check the Doc and the draft.
- The smoke evaluation, run by hand inside the backend container: `railway ssh --service Capstone-backend -- sh -c 'cd /app && python -m jobs.eval --suite smoke'`. The Evaluation page then shows the run.

Done 19 Dec 2026; the results are in [implementation-plan.md](implementation-plan.md) phase 7.

## Things to know on Railway

- **Changes are staged** until you click **Deploy** in the purple bar; a variable or schedule that isn't deployed has no effect. `railway status --json` shows the live cron schedules.
- **To run a cron job now,** use **Run now** on its Cron Runs tab instead of changing the schedule.
- **A run can show "Running" after it has ended,** and **"Crashed" when the job exits with a failure code** (the jobs do this on purpose when a step fails). The logs (`railway logs --service <name>`) show when it really ended and why.
- **`GEMINI_MODEL`:** `gemini-3.8-flash` answered in about 38 s from Railway (19 Dec 2026), longer than the 15-second timeout, so every review waited and then used the fallback. The fast model is set as the main one; check again before switching back.

## Staff sign-in with Cloudflare Access (phase 8, 20 Dec 2026)

Staff sign in with their own email and a one-time code; nobody shares a password.

1. **Zero Trust** (dash.cloudflare.com, Free plan, up to 50 users): Cloudflare gives the team a name, here `shy-cloud-4d22`, so the login page is `shy-cloud-4d22.cloudflareaccess.com`.
2. **Integrations → Identity providers → Add → One-time PIN.**
3. **Access controls → Policies → Add a policy:** `Allowed staff`, Action **Allow**, Include **Emails** → the staff emails.
4. **Access controls → Applications → Add → Self-hosted:** two public hostnames, domain `capstone-support-page.pages.dev` (from the dropdown, subdomain empty) with paths `staff` and `api/staff`; attach the `Allowed staff` policy; Authentication: turn off "Accept all available identity providers", choose **One-time PIN**, turn on **Apply instant authentication**. Its **AUD tag** goes into `CF_ACCESS_AUD` (it isn't secret: it appears in the login page's address).
5. **Backend variables:** `STAFF_OWNER` first, then `STAFF_AUTH=cloudflare`, `CF_ACCESS_TEAM_DOMAIN`, `CF_ACCESS_AUD`; deploy.
6. **Pages variables:** `VITE_STAFF_AUTH=cloudflare`, `BACKEND_URL`; then **Deployments → the latest → Retry deployment**, because variables only apply to a new build.

7. **Team page sync (added 23 Dec 2026, optional):** create an API token (My Profile → API tokens → Create token → Account policy, your account, permissions **Access: Apps and Policies → Edit** and **Access: Policies → Edit**). Put it in `CF_ACCESS_API_TOKEN` and the `Allowed staff` policy's ID (the last part of its address in the dashboard) in `CF_ACCESS_POLICY_ID`; deploy. `CLOUDFLARE_ACCOUNT_ID` is already set for embeddings.

**Adding a person:** on the staff area's **Team** page, with a role: viewer, approver or admin. With the sync on, the backend also adds the email to the `Allowed staff` policy through Cloudflare's API, so they get a code; removing a person takes them off both. Changing a role touches only our database: Cloudflare holds just the email, the role stays with us. If the sync is off or fails (for example the token has expired), the person is still added or removed on the Team page and a message asks you to change the policy by hand; existing sign-ins are unaffected. A verified email that isn't on the Team page sees "No access to the staff area". Don't save an Allowed staff page that was opened before a Team page change: it holds the old list and would overwrite it.

**How the backend trusts it:** the Pages Function forwards `Cf-Access-Jwt-Assertion`; the backend checks its signature against `<team>/cdn-cgi/access/certs`, its audience (the AUD tag), issuer and expiry. Calls without it, for example straight to the Railway address, get 401; the password login answers 400 while this mode is on.

**Going back to the password:** `STAFF_AUTH=password` on the backend, delete `VITE_STAFF_AUTH` on Pages and retry the deployment.

Checked on 20 Dec 2026: sign-in with email and code; an email not on the policy gets no code; the approval of a reply recorded the signed-in email; sign-out; a direct call with no token or a forged one got 401.
