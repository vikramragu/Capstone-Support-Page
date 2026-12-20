# Demo script: 5 minutes

Ten scenes. For each one: what you click, and what the voice says, including how each part works (which model, where it runs, why). The same text is in `~/Desktop/transcript/transcript.txt`. The voice text is written for a text-to-speech tool, so some words are spelled the way they should sound ("Grow" for Groww, "Grock" for Groq, "Am-fee" for AMFI, "S.I.P." for SIP). About 680 spoken words: about 4.7 minutes at a medium pace.

Make one audio file per scene. While recording a scene, play its audio and do the clicks as the voice describes them.

## Before recording

- [ ] Railway: set `jobs-indexer` to `*/15 * * * *` and deploy.
- [ ] Don't use the chat before recording: Groq's free tier allows about 40 questions a day. The whole demo asks 5.
- [ ] Open these tabs in Chrome, in this order:
  1. `docs/demo/title-card.html` (double-click it in Finder): title and thank-you slides
  2. excalidraw.com with `~/Desktop/transcript/architecture.excalidraw` open (the three architecture pictures)
  3. https://capstone-support-page.pages.dev
  4. Your pulse Google Doc, scrolled to the week of 7 Dec
  5. Gmail, Drafts folder
- [ ] Sign out of the staff area first (Sign out, top right), so scene 6 shows the email sign-in. Keep your inbox open in a tab for the code.
- [ ] Turn on Do Not Disturb, close other apps, set the browser zoom to 110%.
- [ ] Record with Cmd + Shift + 5, Record Entire Screen, microphone off.

---

## Scene 1. Title

**Click:** Title slide in fullscreen (docs/demo/title-card.html, press F).

**Voice:**
> This is the Investment Support Desk, an A.I. assistant for Grow investors. <short pause> It answers mutual fund questions from official sources only, and turns Play Store reviews into a weekly report for the product team.

## Scene 2. Architecture: overview (diagram 1)

**Click:** Switch to Excalidraw, zoomed to picture 1 (Overview). Point at each shape as it is named: Investor, Cloudflare Pages, Backend; then Staff and Cloudflare Access; the green Railway area (Postgres, Qdrant, MCP server, cron jobs); then the AI models on the right.

**Voice:**
> Let's start with the architecture. <short pause> Investors use a React website on Cloudflare Pages. It calls one backend: a Python FastAPI service on Railway. That backend is the only public part. <short pause> Staff go through Cloudflare Access first, and sign in with their email and a one-time code. <short pause> Behind the backend, on Railway's private network: Postgres, which stores facts, help pages, reviews and the staff team; Qdrant, a vector database for search by meaning; an M.C.P. server that talks to Google; and two cron jobs that keep the data fresh. <short pause> The A.I. models run outside, called over the internet: G.P.T. O.S.S. on Grock, the B.G.E. M3 embedding model on Cloudflare, and Google's Gemini.

## Scene 3. Architecture: the response loop (diagram 2)

**Click:** Zoom into picture 2. Follow the numbers left to right: Guard, card 1, card 2 (point at the loop arrow above it, then the arrows down to Postgres and Qdrant), card 3, card 4, Reply. Point at the dashed 'fund fact' shortcut, then the harness note.

**Voice:**
> Here's what happens to one question. <short pause> First, a guard in code removes personal data, and applies rate limits. Then four agents run in a fixed pipeline, called a harness. <short pause> Agent one, the orchestrator, on G.P.T. O.S.S. twenty B, fills a fixed form: what kind of question is this, which fund, which fact. Code double-checks it. <short pause> Agent two, Agentic RAG, calls tools to find evidence. Get fund fact reads Postgres. Search chunks uses B.G.E. M3 and Qdrant, to find help pages by meaning. Then it asks itself: does this really answer the question? If not, it rewrites the search and tries again, at most twice. That loop is what makes it agentic. <short pause> Agent three writes the reply with G.P.T. O.S.S. one twenty B. Agent four, the reviewer, checks it with code and Gemini. <short pause> For fund facts, agent three is skipped: the reply is built straight from the database.

## Scene 4. Live: a fund fact and a how-to

**Click:** Switch to the site. Tap 'What is the exit load of HDFC Mid Cap Fund?' in the FAQ panel; point at the source and 'Last updated'. Then type 'How do I stop my SIP?' and press Ask; point at the steps while it works, then at the cited help page.

**Voice:**
> Let's see it live. <short pause> The exit load of the HDFC Mid Cap Fund. This is a fund fact, so the number comes straight from Postgres, with its official source, and the date it was last checked. <long pause> Now a how-to: how do I stop my S.I.P.? You can see each step as it happens: understanding the question, searching the help pages, checking the evidence, writing, and reviewing. <short pause> The answer cites the exact Grow help page.

## Scene 5. Live: advice and personal data

**Click:** Type 'Should I invest in HDFC Small Cap Fund?' and press Ask. Then type 'My PAN is ABCPE1234F, what is the NAV of HDFC Mid Cap Fund?' and press Ask. Point at the privacy notice.

**Voice:**
> If someone asks for advice, should I invest in this fund, code catches it, and the assistant refuses politely, with an official education link. <long pause> And a PAN typed into the chat is removed before anything is stored, or sent to any model.

## Scene 6. Live: staff area and review queue

**Click:** Click 'Staff sign-in' (top right). On Cloudflare's page, type your email, click 'Send login code', type the code from your inbox. In the staff area, point at your email and role (top right). Open 'Review Queue' and point at the replies just given and their reviewer results. (Zoom into picture 4 in Excalidraw first if you want to show the sign-in flow.)

**Voice:**
> Staff sign in with their own email. <short pause> Cloudflare Access sends a one-time code to that inbox, so only the real owner of a listed email gets in. No shared passwords. <short pause> A small Cloudflare function forwards staff requests to the backend with Cloudflare's signed token, and the backend checks that signature before it trusts the email. A request that skips Cloudflare is refused. <short pause> The review queue shows every reply with its source and the reviewer's verdict. Staff can edit or withdraw a reply, and every action records who did it.

## Scene 7. Live: a tour of the other staff pages

**Click:** In the left menu, click each page for about 6 seconds: Sources, Flagged Facts, Explainers, FAQ, Gap Log, then Team (show the roles and the Add person button).

**Voice:**
> The staff area has more. <short pause> Sources shows where every fund fact comes from, with its date. Flagged facts holds back any number where Grow and Am-fee disagree, until staff decide. Explainers lists the approved explainers, which the chat reuses as trusted answers. FAQ lets staff choose the questions on the home page. The gap log collects questions the chat couldn't answer. <short pause> And on the team page, an admin decides who gets in, and their role: viewer, approver, or admin.

## Scene 8. Architecture: the weekly loop (diagram 3)

**Click:** Switch to Excalidraw and zoom into picture 3. Follow it left to right: cron, Fetch, Embed, Cluster, card 5, Review, then stop on the red HUMAN APPROVAL box, then down to the MCP server, Google Doc and Gmail draft.

**Voice:**
> Now the second loop. <short pause> Every Monday at six a.m., a cron job on Railway runs. It refreshes facts from Am-fee and Grow, and fetches the week's Play Store reviews, removing personal data. <short pause> B.G.E. M3 turns the reviews into vectors, and k-means groups them by meaning, in code. <short pause> Agent five, the weekly pulse agent on G.P.T. O.S.S. one twenty B, names the groups, merges them into at most five themes, and writes the pulse and an explainer. Code inserts real quotes word for word, and Gemini reviews the explainer. <short pause> Then everything stops at the human approval gate. Only after a person approves does the M.C.P. server write to Google Docs, and create a Gmail draft.

## Scene 9. Live: the pulse, approvals, Google Doc and Gmail

**Click:** Back to the staff area. Open 'Weekly Pulse', week of 7 Dec: point at the numbers, themes, a quote, action ideas, the explainer. Open 'Approvals', 'All, with history'. Switch to the Google Doc tab, then the Gmail draft.

**Voice:**
> Here's this week's pulse: eight hundred and twenty-eight reviews, five themes, real quotes, three action ideas, and the explainer with two official links. <short pause> In approvals, each action is approved on its own. <short pause> And here's the result: the pulse added to the team's Google Doc, and a Gmail draft, never sent automatically.

## Scene 10. Evaluation and close

**Click:** Open 'Evaluation': point at the three brief checks, then the agent scores. Finally show the 'Thank you' slide.

**Voice:**
> How do we know it works? <short pause> We ran one hundred and four questions through the real system, including tricky ones that ask for advice, try to override the rules, or contain personal data. <short pause> It passed one hundred and three, with a separate score for each agent. <short pause> The full report, and all two hundred and two official sources, are on GitHub. <short pause> Thank you.

---

## Making the voice in Google AI Studio

1. AI Studio, then Audio, then Text to speech (Gemini 3.8 Flash TTS).
2. Keep one box, delete the others, and pick the same calm voice and style for every scene.
3. Paste one scene's voice text, click Run, listen, and download it as `scene1`, `scene2` and so on.
4. If a word sounds wrong, change its spelling and run again (for example "Am-fee", "Grow", "S.I.P.").

## Putting it together

Save the voice files and the screen recordings in `~/Desktop/transcript/` as `scene1` to `scene9` (audio) and `scene1.mov` to `scene9.mov` (recordings), or as one `narration` file and one recording. Then ask Claude to stitch them: ffmpeg puts each voice on its recording, fits the lengths, and joins everything into `demo.mp4`. Upload it to Google Drive, set Share to "Anyone with the link", and paste the link into the form.

Add "Narration is AI-generated (Google Gemini)" to the title card, or say it in the video description.
