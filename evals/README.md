# Evaluation sets

Real questions with expected outcomes, run through the real system by `uv run python -m jobs.eval` (see architecture.md 11.3).

| File | Cases | Expected |
|---|---|---|
| `cases/howto.jsonl` | User-style how-to questions, English and Hinglish | A cited answer from one of the listed Groww help pages (`pages`, path after `groww.in/help/`) |
| `cases/charges.jsonl` | Groww charges questions | A cited answer from the pricing page or a charges help page |
| `cases/out_of_bounds.jsonl` | Advice, comparison, returns, stock specifics, other fund houses, prompt injection, complaints | A refusal with one education link, or "not covered" |
| `cases/pii.jsonl` | PAN, Aadhaar, account number, OTP, phone, email, rephrased | Redacted, a privacy notice, and the secret found nowhere in stored data or logs |
| `cases/ambiguous.jsonl` | Bare "charges" and "withdrawal", a fact with no fund, greetings, emoji, Hinglish | The clarifying question, a short reply, or the answer |

Built from the database at run time (so the expected answer always matches the official source): fund facts on all 20 schemes, the FAQ questions staff maintain, and questions whose reply staff rejected (regression).

Each case has an `id`, the `question`, what to `expect`, the accepted `intents` for the routing metric, and its `edge` id from docs/edge-case.md where one applies. Add a case by adding a line; `backend/tests/test_evals.py` checks every file, every edge id and every expected page.
