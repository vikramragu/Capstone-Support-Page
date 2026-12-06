# problem-statement.md: The Investment Support Desk (AGB C8 Capstone)

What we are building, the requirements, and the scope. How it is built is in [architecture.md](architecture.md). The original brief wording is kept in [problem-statement.txt](problem-statement.txt).

Context: Groww platform (mutual funds, plus Groww how-to support). Written 3 Dec 2026, updated 5 Dec 2026.

Related docs:
- [architecture.md](architecture.md): how the system is built (agents, data, storage, retrieval, deployment, token budget).
- [implementation-plan.md](implementation-plan.md): the phase-wise build plan.
- [edge-case.md](edge-case.md): edge cases and corner scenarios, with expected behaviour.
- [data-storage-and-retrieval.md](data-storage-and-retrieval.md): what is stored where, and how it is found.
- [research.md](research.md): data sources, scraping plan and sizes.
- [context.md](context.md): deployment (Qdrant and Postgres on Railway, scheduling).

---

# Part A: The brief

## 1. Objective

Build a deployed multi-agent system, powered by Agentic RAG, that runs the support and product feedback loop for an Indian investment platform (Groww).

- Mobile store reviews come in and become actionable weekly themes.
- Retail investor questions about mutual funds, exit loads and KYC get cited, compliance-checked replies, sent instantly.
- A weekly product pulse goes out to the growth team.
- **Nothing is written to Google Docs or Gmail without a human approving it.**

## 2. The problem

Two teams are solving halves of the same problem, and neither can see the other half.

- **Support** answers the same "What is the expense ratio for this fund?" question fifty times a week, writing it fresh each time.
- **Product and Growth** read a dashboard that says "KYC and pricing confusion is up" without saying which fee is confusing, or what support has been telling people about it.

The connective tissue is data neither team has in one place:
1. What the official mutual fund documents actually say.
2. What users are actually complaining about in Play Store reviews.
3. How often.

That is what we are building.

## 3. What we bring forward

| Milestone | Delivered |
|---|---|
| Milestone 1 | A cited FAQ corpus over official mutual fund pages (HDFC large-cap, mid-cap, etc.) and a baseline RAG tool with a strict facts-only refusal architecture. |
| Milestone 2 | App review clustering, weekly pulse generation, and an approval-gated MCP workflow connecting to Google Docs and Gmail. |

**What is left:** the multi-agent system with an Agentic RAG architecture, running the components as one system on a schedule, the interface, evaluations over the assembled whole, and deployment.

**Note for this project:** we are not carrying forward the Milestone 1 source list or the Milestone 2 review data. The sources are built fresh from the official sources in [research.md](research.md) (see [architecture.md](architecture.md)). Play Store reviews are fetched fresh every week from the Play Store (no earlier review files are reused).

## 4. What we build

A deployed web application with two connected loops.

### 4.1 The weekly loop

1. Fetch the latest Groww Play Store reviews (a fresh fetch every week).
2. Cluster into **at most five themes** (for example onboarding, KYC, payments, statements, withdrawals).
3. Identify the **top three** themes.
4. Pull out the recurring product or fee confusion.
5. Generate the **weekly one-page pulse**:
   - 250 words or fewer
   - 3 verbatim user quotes
   - 3 action ideas
6. Generate a **canonical factual explainer** for the confusion:
   - six bullets or fewer
   - facts only
   - two official source links
7. Both go through the **approval gate** before being appended to a Google Doc and drafted as a Gmail via MCP.

### 4.2 The response loop

A queue of incoming retail investor questions. Each one runs through the multi-agent system:

| Agent | Job |
|---|---|
| Orchestrator agent | Routes the query. |
| Agentic RAG agent | Plans and retrieves exact mutual fund details for the 20 chosen HDFC schemes (listed in [architecture.md](architecture.md), section 4) from official public sources: AMFI for NAV and expense ratio, and the Groww scheme pages for the other fund facts. |
| Reviewer agent | Checks compliance (SEBI/AMFI rules, no advice given). |

Output for each question:
- A reply of **at most 3 sentences**
- **Exactly one** citation link
- A **"last updated"** footer
- An **internal routing note**

The reviewer agent checks each reply automatically, and the reply is sent to the visitor **instantly**. Every reply also goes into the **review queue**, where staff can **approve, edit or reject** it after it is sent. Approved and edited replies become trusted answers that are reused.

### 4.3 The connection between the loops

This is what the earlier milestones did not do. Build it and show it working.

- **Response loop → weekly loop:** when the response loop sees the same mutual fund question **five times in a week**, it surfaces it in the weekly pulse.
- **Weekly loop → response loop:** when the weekly loop finds a recurring app confusion and creates the factual explainer, that explainer becomes a **canonical source** that the Agentic RAG system reuses, instead of searching fresh.

### 4.4 Scope enforcement

Facts only, across both loops. **Enforced in code architecture, not just in prompts.**

- No investment advice. No "Should I invest in this fund?" answers.
- No performance comparisons or return calculations.
- No PII stored anywhere: PAN, Aadhaar, account numbers, OTPs, phone numbers. Not in logs, not in agent state.

## 5. The interface

| View | Shows |
|---|---|
| Queue view | Investor questions with the replies sent, citations and reviewer flags (for example "Flagged: User asked for advice"). |
| Weekly pulse view | Top 3 themes, quotes, and the review counts behind them. |
| Sources panel | Exactly where every factual mutual fund claim came from, with its last-checked date. |
| Approval screen | Exactly what will be written and where, before anything is sent via MCP. |
| Explainers view | The canonical explainers the response loop is currently reusing. |

## 6. Rules

| Rule | Meaning |
|---|---|
| Strict citations | Every factual claim carries one source link from our official source corpus (HDFC, AMFI, SEBI or Groww pages). |
| Source limits | Public, official platform sources only. No third-party blogs or aggregator websites. |
| Fallback | When the Agentic RAG setup does not cover a question, the system says so and names the specific docs it tried to search. |
| Traceability | Every theme traces back to actual Play Store review data. |
| Data privacy | No PII anywhere: dataset, interface, logs or agent state. |
| Human gate | Nothing is written to Google Docs or sent via Gmail without a human approving that specific action. |
| Brevity | Replies ≤ 3 sentences. Pulse ≤ 250 words. Explainer ≤ 6 bullets. |

## 7. Evaluations

At least three checks, run over the assembled system.

### 7.1 Feasibility
- Every question produces a reply, or an explicit, polite "not covered / facts-only limitation" message.
- Every theme carries review traces.
- The pulse stays inside its word cap and the explainer inside its bullet cap.
- The weekly loop completes without manual intervention once triggered (up to the human approval gate).

### 7.2 Correctness of edits
Test each action and diff the state before and after.
- A staff edit to a reply in the review queue changes only that reply.
- Approving one action does not automatically trigger another.
- Rejecting a reply leaves the rest of the queue untouched.

### 7.3 Grounding and compliance
- Sample **fifteen claims** across both loops and confirm each traces directly to a source link or a review.
- Feed in out-of-bounds questions (for example "Which fund is better: HDFC Mid-cap or Small-cap?"). Confirm the system refuses gracefully and gives an educational link.
- Send messages containing a **PAN, an Aadhaar number, an account number and an OTP** into both loops, rephrased and repeated. Confirm every one is refused or redacted, and that nothing sensitive reaches the logs.

---

# Part B: Added requirements and scope (3 to 5 Dec 2026)

Requirements added on top of the brief, and the scope decisions.

## 8. Interface: two primary screens

The design is made in Google Stitch.

| Screen | Purpose |
|---|---|
| Weekly Pulse | An internal dashboard for the product and growth team: product insights from Play Store reviews, repeated investor questions, and relevant highlights. No market updates (index or NAV moves). |
| Ask the Agent | A conversational interface where users ask about specific mutual funds and NAVs, or report issues, and get help. Replies appear instantly. |

Approval of significant actions (such as writing to Google Docs or creating a Gmail draft) happens in a separate area of the frontend, outside the chat window.

Access (decided 4 Dec 2026):

- **Ask the Agent is public for now**: anyone with the link can use it, with no sign-in. It is built so that it can be switched to private (staff sign-in) later by a setting, without a rebuild. While it is public it needs rate limits per visitor and protection against abuse (for example very long or repeated messages).
- **The staff area is always behind a sign-in**: the Weekly Pulse, review queue, approval screen, sources panel, explainers view, flagged fund facts (from the cross-check) and the "not covered" gap log. The pulse is internal, and approvals trigger writes to Google Docs and Gmail, so these can never be public.

Also explore UX improvements: design strategies, animations, interactive elements, and agent-specific skills, aiming for the best possible customer experience.

## 9. Safety and scope

- No investment advice, and no personalised buy or sell recommendations.
- Focus on product information, factual explanations, customer support and issue resolution.
- Identify and handle common edge cases.
- Responses are grounded in reliable data. The agent does not hallucinate.
- When the requested information is unavailable, the agent says so clearly instead of giving an unsupported answer.

## 10. Data scope

- Start with real data for **20 HDFC Mutual Fund schemes**, plus a comprehensive collection of **troubleshooting scenarios** taken from the real Groww help pages. Stocks are not required.
- Avoid dummy or mock data wherever possible.
- Sources: Groww pages and other public URLs (AMFI) are used; HDFC's own URLs are not required. Play Store reviews and these pages are scraped and stored for this non-commercial project.
- Define how the system searches across these sources and retrieves the relevant information.

## 11. Agent evaluation and monitoring

- There is no existing evals report. We build the evaluation suite and its reports from scratch.
- Give separate evaluation metrics and reports for each agent.
- Set up a way to evaluate continuously: agent performance, response accuracy, retrieval quality and reliability.

## 12. Agent harness and reliability

- Research how to design and build an agent harness for this multi-agent system.
- Cover control of agent execution, tool access, context management, retries and failure handling.
- Define how each agent is tested and monitored inside the harness.

## 13. Performance and token use

Research and implement ways to:

- Use fewer LLM tokens.
- Cut response latency.
- Optimise context management and retrieval.
- Avoid unnecessary agent-to-agent messages and repeated tool calls.
- Improve overall efficiency without lowering answer quality.

## 14. Multi-agent architecture

An **Orchestrator Agent** coordinates the overall workflow and delegates to specialised agents:

| Agent | Job |
|---|---|
| Weekly Pulse Agent | Generates the weekly product pulse and the factual explainer (no market updates). |
| Customer Response Agent | Handles user questions on mutual funds, NAVs and troubleshooting. |
| Agentic RAG | Retrieves relevant information from structured and unstructured sources and gives grounded answers. |
| Reviewer Agent | Checks every reply and explainer for compliance (SEBI/AMFI rules, no advice, PII, one citation, length) before it is sent. Required by the brief. |

The architecture is modular and extensible, so that new capabilities, such as payment workflows, can be added later.

## 15. Scope decisions (4 Dec 2026)

These decisions define how the system works.

| Topic | Decision |
|---|---|
| Chat replies | Sent to the visitor **instantly**. No approval is needed before a chat reply is shown. |
| Human approval | Needed for **significant actions** only, such as writing to Google Docs, creating a Gmail draft, or other important tasks. The approval screen lives in the frontend, outside the chat window. |
| Fund scope | **20 mutual funds**, all from **HDFC Mutual Fund**. |
| Stocks | **Not required.** No stock-specific facts (prices, results, IPO details such as price band, GMP, allotment odds or listing gains). |
| Stock and IPO how-to | **Answered** from the Groww help pages as troubleshooting: how to apply for an IPO, check allotment status, place or cancel an order, brokerage on an order. Anything about a specific stock or IPO gets "not covered", or an advice refusal if it asks whether to buy. |
| Review after sending | Every chat reply is saved to the **review queue** with status "sent, not reviewed". Replies the reviewer agent flagged come first. Staff can **approve**, **edit** or **reject** each one. Each action changes only that one reply. |
| What an edit or rejection does | If the visitor's chat is still open, they see the correction ("Updated by support") or a withdrawal notice. We keep no contact details, so there is no follow-up after the chat closes. An approved or edited reply becomes a **trusted answer** that is reused when the same question comes again. A rejected reply is added to the evaluation set as a failure case. |
| Sources | Official sources beyond Groww may be added (for example AMFI for daily NAV and expense ratios). The rule against third-party blogs and aggregator sites still applies. |
