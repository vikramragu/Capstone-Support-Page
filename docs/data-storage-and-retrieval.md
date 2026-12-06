# data-storage-and-retrieval.md: What is stored where, and how it is found

A plain-words explanation of where the data comes from, where it is stored, how it is cleaned, and how it is found again.

## Flow in one line

Official sources -> clean and normalise (remove PII first) -> store in SQL or vector -> chat question uses an exact lookup in SQL or a search by meaning in the vector store.

```
GETTING DATA IN (runs on a schedule)

  AMFI NAV file + TER ----\
  Groww scheme pages ------\
  Groww help + pricing ----->  Clean and normalise  ----->  SQL (Postgres)       exact facts, records
                           /    (remove PII first)    \
  Play Store reviews -----/                            ----> Vector (Qdrant)     passages by meaning

ANSWERING A CHAT QUESTION

  Visitor question ----->  Exact lookup in SQL            (NAV, exit load, TER)
                     \-->  Search by meaning in vector    (how-to help, explainers, trusted answers)
```

## Part 1: Where the data comes from and where it goes

| Data | Comes from | Goes into | Why there |
|---|---|---|---|
| NAV (daily price of a fund) | AMFI NAV file | SQL | One number per fund per day. |
| Expense ratio (base and total) | AMFI TER export | SQL `fund_facts` | Exact values with their "as on" date. |
| Exit load, minimum SIP and lumpsum, lock-in, benchmark, fund manager, risk level, objective | Groww scheme page (one per fund) | SQL `fund_facts` | Short exact values, each with its source link and date. |
| Check between sources | Groww's NAV and expense ratio compared with AMFI's for the same date | SQL `fact_checks` | A mismatch keeps the fact out of replies until staff confirm it. |
| Help articles | A needs-based set of Groww help pages (about 100 to 150 to start) | Vector | Same: text searched by meaning. Grows from the "not covered" gap log. |
| Groww platform charges (brokerage, account fees) | Groww pricing pages | SQL `platform_charges`, plus page text in vector | Exact amounts with source link and last-checked date; the text helps with wording questions. These are Groww's charges, not fund charges. |
| Excluded help articles | Chosen by us (for example the instant-credit withdrawal page) | SQL `source_excluded` | Keeps a record of what we left out and why. |
| Canonical explainers | Made by the weekly loop, human approved | SQL, plus vector | Text saved in SQL; a vector copy is how it is found. |
| Play Store reviews | Fresh weekly fetch from the Play Store (`google-play-scraper`) | SQL | Rows to count and group, not to search by meaning. They are embedded only while being clustered into themes, and never stored in Qdrant. |
| Questions, drafts, approvals | Ask the Agent chat and the question queue | SQL, plus vector | Records that need exact tracking. The redacted question also gets a vector copy (Qdrant `questions`) so repeats can be grouped. |
| Trusted answers | Replies approved or edited by staff | SQL, plus vector | Text saved in SQL; a vector copy (Qdrant `trusted_answers`) is how it is found and reused. |

Rule of thumb: SQL holds exact values and records. Vector holds paragraphs of text.

The vector store is Qdrant, running separately from Postgres. pgvector is deliberately not used. Each chunk has a `chunk_id` that links its vector in Qdrant to its row in Postgres. Postgres stays the source of truth, and the vectors can always be rebuilt from it.

## Part 2: How each one is retrieved

| Store | Search type | Example |
|---|---|---|
| SQL | Exact lookup by fund id | "NAV of HDFC Flexi Cap" finds the fund, then reads the NAV row. |
| SQL | Exact lookup of a Groww charge | "Account maintenance charge on Groww" reads the `platform_charges` row. If the user just says "charges", the chat asks first: fund charges or Groww charges? |
| SQL | Fuzzy match on names (handles typos like "hdfc flexicap") | Finds the right fund name before the lookup. |
| Vector | Search by meaning | "How do I change my phone number?" finds the help article even if the words differ. |

Fuzzy search is only for matching fund names. It is not used for answering questions.

## Part 3: Cleaning and normalising

1. Remove PII first, before anything is saved, logged, or sent to an LLM or the embedding API: PAN, Aadhaar, bank account numbers, phone numbers, OTPs, email addresses, reviewer names.
2. Normalise names: lowercase, strip punctuation, map plan types (Direct/Regular, Growth/IDCW), so "HDFC Flexi Cap Fund - Direct - Growth" matches what users type.
3. Parse each fund source:
   - **AMFI NAV file:** text split by semicolons, with heading lines to skip. Keep our 20 scheme codes, skip "N.A." values, turn dates into `YYYY-MM-DD`, and skip the run if the date hasn't changed.
   - **AMFI TER export:** check that the column names and all 20 schemes are present, otherwise stop and alert. Keep the Direct Plan columns and the latest date.
   - **Groww scheme page:** read the embedded JSON.
     - Reject the page if its AMFI code isn't our scheme.
     - Keep only the fields we need: drop returns, ratings, holdings and peer comparisons.
     - Trim text, turn amounts into numbers and lock-in into months.
     - Read the risk level from the current field, not `nfo_risk`.
     - Flag labels that aren't official.
     - Update a fact only when its value changes, keeping the old value as history.
4. Split documents into chunks of about 200 to 300 tokens, with an 80-token overlap between neighbouring chunks, keeping the page number and link with each. The overlap is a starting value, to be tuned by the retrieval evaluation.
5. Turn each chunk into an embedding (a list of numbers that captures its meaning) with Cloudflare Workers AI (`@cf/baai/bge-m3`, multilingual), using one embedding model for storing, searching, clustering reviews and grouping questions.
6. Remove duplicate reviews by review id.
7. Save the source link and date with every fact, so the sources panel can show where it came from.
8. Check facts between sources: compare Groww's NAV and expense ratio with AMFI's for the same date. A match goes live. A mismatch, or a value that can't be read, is flagged and kept out of replies until a person confirms it in the staff area.
9. If any check in a job fails, the job stores nothing and alerts staff. It never keeps half a run.

## Part 4: What happens when someone types a question

1. PII in the question is redacted first, before the question is logged, saved, or sent to any model. Only the redacted text goes further. It is then checked for advice requests, and advice gets a polite refusal.
2. If it names a fund and a simple fact like NAV or exit load, it is an exact lookup in SQL.
3. Otherwise it is a search by meaning in the vector store: explainers and trusted answers first, then help articles.
4. If nothing matches well enough, the reply says "not covered" and names the documents it searched.
5. The reply is written in 3 sentences or fewer, with one source link. If the reply uses an explainer, the link is the official page from that explainer that supports the reply, never the explainer itself.
6. The question is grouped with earlier questions that mean the same thing (by embedding similarity). A group asked 5 or more times in a week is surfaced in the weekly pulse.

An LLM reads the question and picks the right lookup, so typos and odd phrasing are handled. It only writes the reply from what the database returned.
