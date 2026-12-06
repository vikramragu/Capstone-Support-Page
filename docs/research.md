# research.md: Data Sources, Scraping Plan and Sizes (Investment Support Desk)

Replaces search.md. Research date: 2 Dec 2026.

How to read the status tags:
- **VERIFIED**: I opened the page or file in this research and saw the detail.
- **PARTLY**: I saw part of it (for example, a truncated page).
- **UNVERIFIED**: from a search snippet or memory. Check before building on it.

My sandbox shell could not reach AMFI or HDFC on 2 Dec, so nothing was downloaded in full then. The phase 0 checks on 5 Dec 2026 were run from the project machine; their results are marked "Phase 0" below. Sizes are estimates unless marked measured.

---

## 1. Verdict: which sources do we use?

| Source | What it has | Verdict |
|---|---|---|
| AMFI NAV file | Daily NAV for every scheme | **USE** (official, citable) |
| AMFI TER data | Expense ratios: base, brokerage, transaction cost, levies and total, per day, Direct and Regular | **USE** (official, citable; the source of truth for expense ratio). NAV history is not used (decided: latest NAV only). |
| HDFC documents (KIM, SID, factsheet, TER Excel) | Document text, scheme facts | **NOT USED** (decided 5 Dec 2026: HDFC URLs are not required). `hdfcfund.com` also blocks all automated requests (2C). Fund facts come from AMFI and Groww. |
| Groww Help Center | How-to and troubleshooting answers (KYC, payments, withdrawals, bank accounts, IPO, mutual funds) | **USE** (official Groww, citable) |
| Groww pricing pages | Groww's own platform charges (brokerage, account fees, KYC modification) | **USE** (official Groww, citable). Not fund charges. |
| Groww scheme pages (one per fund) | Exit load, minimum SIP and lumpsum, lock-in, benchmark, fund manager, risk level, objective (plus NAV and expense ratio) | **USE** (decided 5 Dec 2026, replacing "cross-check only"). The source of truth for these structured facts, and cited. Its NAV and expense ratio are used only to check AMFI's. See 2K. |
| Groww Mutual Fund (Groww's own AMC) | Scheme documents on AMFI's portal, NAV page | **NOT USED** (decided: all 20 funds are HDFC). Kept in 2J for reference. |
| Play Store reviews (fresh weekly fetch) | User complaints for the weekly loop | **USE** (feedback tier, never cited) |
| Kaggle and GitHub mutual fund datasets | Copies of AMFI NAV data | **TEST OR CROSS-CHECK ONLY**. They repackage AMFI data, so go to AMFI directly. Not citable. |
| Hugging Face datasets | Generic app reviews, a TER-change dataset, sample Q&A | **TEST ONLY**. No Groww review dataset found. Not citable. |
| Reddit | Discussion posts | **SKIP** (see 2F). Access is closed to new apps, and it is not Play Store data. |
| Paid review reports and scrapers (Kimola, Apify, Bright Data) | Resold or summarised reviews | **SKIP**. Paid, and third-party. |

Short answer to "Kaggle or Hugging Face?": neither is a source for answers. The brief allows only official platform sources, and I found no Groww review dataset on either. Both are only useful for testing code.

---

## 2. Source by source

### 2A. AMFI NAV file (latest NAV, fund list)

- **URL:** `https://www.amfiindia.com/spages/NAVAll.txt`, which currently redirects (302) to `https://portal.amfiindia.com/spages/NAVAll.txt`. Use the portal URL and follow redirects. **VERIFIED**
- **Format:** plain text, semicolon-delimited, blank lines between sections. **VERIFIED**
- **Header seen today:** `Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;Scheme Name;Plan;Option;Net Asset Value;Date` (8 columns). **PARTLY.** Older copies of the file show 6 columns (no Plan and Option), so detect columns from the header instead of hard-coding positions.
- **Structure:** category lines like `Open Ended Schemes(Debt Scheme - Gilt Fund)`, then an AMC name on its own line, then that AMC's rows. The parser must track the current category and AMC.
- **Missing values:** `-` for an ISIN that doesn't apply, empty Plan or Option fields, and NAV of 0 for some legacy or segregated entries.
- **Example row:** `135762;INF846K01WO1;-;Axis Children's Fund;Direct Plan;Growth Option;31.7673;01-Dec-2026`
- **Date seen:** most rows were 01-Dec-2026, with some old dates (2017, 2020) for legacy plans.
- **Size:** about 1.5 MB (the fetch reported 1,534,639 characters). A public GitHub repo built from this data says it adds "6,000+ new NAV records daily", which suggests roughly 6,000 to 10,000 schemes. **Estimate**
- **History:** the NAV download page says "one can download historical NAV for a maximum period of 90 days at a time". **VERIFIED.** Not used: we keep only the latest NAV (decided), because the brief bans return calculations.
- **Scrape method:** one HTTP GET a day, parse, upsert. No HTML scraping.
- **Cron:** daily, after AMFI publishes (evening). Check the date column and skip if unchanged.
- **NAV date can differ from the Groww app.** AMFI is the official common source for NAV: fund houses must publish NAV there by a deadline each business day. I could not find Groww stating which feed its app uses, so the app may show a different NAV date or time than our file. Always show the NAV date in the reply and never imply it matches the app.
- **Where NAV comes from, and a caution:** fund houses' own scheme documents say the AMC updates NAV on AMFI's website by a fixed evening deadline (11.00 p.m. in the Groww Mutual Fund documents I read), and also on its own site. So AMFI is the common official source for NAV. I could not find Groww stating which feed its app uses. The Groww app may therefore show a different NAV date or time than our AMFI file. **Always show the NAV date in the reply and cite AMFI.**

### 2B. Expense ratio (TER)

- **HDFC TER reports:** `https://www.hdfcfund.com/statutory-disclosure/total-expense-ratio-of-mutual-fund-schemes/reports` lists monthly Excel downloads ("TER Report for January, 2026"). **VERIFIED**
- **HDFC expense-change notices:** `.../total-expense-ratio-of-mutual-fund-schemes/notices` lists PDFs like "HDFC Large Cap Fund Notice for Expense change 07-04-2026 DP WEF 16-04-2026". Useful for "when did the expense ratio change". **VERIFIED**
- **AMFI TER page:** `https://www.amfiindia.com/ter-of-mf-schemes`. Its disclaimer now refers to **Base Expense Ratio** under "Regulation 66(7) of SEBI (Mutual Funds) Regulations, 2026", with statutory levies (GST, STT and others) shown separately. **VERIFIED**, except the year: the long-standing regulations are dated 1996, so re-check the year on the page before quoting it. So "expense ratio" may now mean base plus levies. Check which number each source shows, and label it that way in answers.
- **Fields (from the community `amfipy` client, which wraps AMFI):** ISIN, TER, TER_addl_exp, TER_total, Month, with values as strings. **UNVERIFIED** against the live page. `amfipy` is a helper library, not a source, so always cite the AMFI or HDFC page.
- **Conflict risk:** one article reports two AMC publications showing different TER for the same scheme. Store the report month with every value and show "as on".
- **Scrape method:** download the Excel with a plain GET after finding the link on the reports page, parse with pandas, keep only the 20 chosen HDFC schemes. **Replaced, see below.**

**Phase 0 results (5 Dec 2026, VERIFIED):**

- **HDFC TER reports page: blocked** ("403 Access Denied", see 2C). Not used.
- **AMFI TER page year:** the page says "SEBI (Mutual Funds) Regulations, **2026**" in all three places (Regulations 66(7), 66(9) and 66(10)). It lists Base Expense Ratio (BER), Brokerage cost, Transaction cost and Statutory levies separately.
- **AMFI TER data:** the page loads its data from AMFI's own API (found in the page script), and a plain request works:
  - Months: `https://www.amfiindia.com/api/populate-ter-month?year=2026-2027`, which returns `MonthNumber` values such as `11-2026`.
  - Excel for one fund house and month: `https://www.amfiindia.com/api/populate-te-rdata-revised?MF_ID=9&Month=11-2026&strCat=-1&strType=-1&excel=true`. `MF_ID=9` is HDFC Mutual Fund. The page's own "download" button uses this call.
  - **Columns:** NSDL Scheme Code, Scheme Name, Scheme Type, Scheme Category, TER Date, then for Regular and for Direct: Base Expense Ratio, Brokerage cost, Transaction cost, Statutory Levies (incl. GST) and Total TER (%).
  - **Coverage:** Nov 2026 had 3,353 rows: 112 HDFC schemes × one row per day. All 20 of our schemes are present, with the same names as the AMFI NAV file. A Dec 2026 file was also available.
  - **Example:** HDFC Mid Cap Direct, 30 Nov 2026: 0.59% base, 0.73% total.
  - **Caution:** this API is not documented for public use and could change. Check the columns and the 20 schemes on every run, and alert staff if they don't match rather than guess.
- **Decision:** AMFI TER data is the source of truth for expense ratio. Store base and total, and quote the total with its date.

### 2C. HDFC fund documents (the core source)

- **KIM list:** `https://www.hdfcfund.com/mutual-funds/fund-documents/kim`. **VERIFIED**
- **SID list:** `https://www.hdfcfund.com/mutual-funds/fund-documents/sid`. **VERIFIED**
- **Factsheets:** monthly PDF, for example `https://files.hdfcfund.com/s3fs-public/2026-08/HDFC MF Factsheet - July 2026.pdf`. **VERIFIED** from a search result.
- **PDF URL pattern (KIM):** `https://files.hdfcfund.com/s3fs-public/KIM/{YYYY-MM}/KIM_{Scheme Name} dated {Month D, YYYY}[_n].pdf?VersionId={token}`. SID follows the same pattern under `/SID/`. **VERIFIED**
- **Important catch:** the page text I could read listed only 10 documents per tab, and the KIM and SID lists did not show the same schemes. The page has a filter control, so the full list probably loads by scheme selection. **A browser check is needed to see how to list all documents for the chosen schemes.**
- **Document dates:** KIM and SID entries I saw were dated 25 Nov 2026, which shows documents are updated often. Store the date.
- **Size (from an earlier look, UNVERIFIED):** one SID ran about 148 pages and one KIM about 17 pages. That gives about 300 to 500 chunks per SID and 50 to 70 per KIM.
- **Scrape method:** a headless browser (or the site's own call, if found in the network tab) to list documents, then a plain GET for each PDF, then PDF text extraction, then chunking.
- **What to extract:** scheme objective, benchmark, asset allocation, exit load, minimum lumpsum and SIP, lock-in (ELSS), riskometer, plan and option names, fund managers, and "as of" date.

**Phase 0 results (5 Dec 2026, VERIFIED):**

- **hdfcfund.com blocks all automated requests.** Every request returned "403 Access Denied" from Akamai bot protection:
  - the KIM page
  - the TER reports page
  - the PDF file server (`files.hdfcfund.com`)
  - `robots.txt`

  We don't work around the block (no faked browser, no headless browser). It's HDFC's choice, and a scraper that evades it would also be fragile.
- **SEBI hosts HDFC documents, but old ones.**
  - SEBI's filings pages list HDFC Mutual Fund with 91 SIDs and 398 KIMs: `https://www.sebi.gov.in/sebiweb/other/OtherAction.do?doGetFundDetails=yes&type=3&mfId=19` (type 2 is SID, 3 is KIM).
  - All 20 schemes are there, some under old names: HDFC Top 100 (now Large Cap), HDFC Mid-Cap Opportunities (now Mid Cap), HDFC Capital Builder Value (now Value).
  - But the files sit under `sebi_data/mutualfundfile/nov-2024/`. The Mid Cap KIM opened says "dated November 21, 2024", uses the old name, and gives the riskometer "as on September 30, 2024".
  - Too old to serve. HDFC's own documents are dated Nov 2026.
- **AMFI** doesn't host per-scheme KIMs or SIDs for HDFC. Its HDFC member page links only the SAI.
- **Decision (5 Dec 2026): HDFC URLs are not required.** No HDFC documents are used, not even downloaded by hand. Structured facts come from Groww (2K), and NAV and TER from AMFI (2A, 2B). Deeper document questions (for example how the "15% free units" rule works) get "not covered". (An earlier plan to download the 20 KIMs by hand was dropped.)
  - SIDs and factsheets are left out for now.

### 2D. Groww Help Center

- **robots.txt:** `https://groww.in/robots.txt`. It disallows `/dashboard/`, `/onboarding/`, `/pages/*`, `/v1/api/*`, `/mutual-funds/filter?*`, `/mutual-funds/compare/*`, `/user/` and others. **`/help` is not mentioned**, so it is not disallowed. **VERIFIED.** robots.txt is not legal permission, so read Groww's terms too.
- **Sitemap:** `https://groww.in/support-sitemap.xml`. **PARTLY** (the page was truncated). Roughly 500 URLs in the first 100,000 of 231,394 characters, which suggests about 1,100 in total. **Estimate**
- **Paths seen:** `/help/mutual-funds/...` (SIP, autopay, orders), `/help/stocks/...` (including IPO), `/help/payments/...`, `/help/my-account/...` (including KYC), `/help/fds/...`, `/help/gold/...`, `/help/us-stocks/...`.
- **Sample URLs:** `/help/mutual-funds/mf-sip/how-to-cancel-my-sip`, `/help/stocks/sx-ipo/how-to-invest-in-ipo`, `/help/my-account/ma-kyc/how-can-i-get-my-full-kyc-done`.
- **Warning:** every `lastmod` in the sitemap is 2023-11-01, so it cannot tell you what changed. Store a content hash instead.
- **Phase 0 results (5 Dec 2026, VERIFIED):**
  - **Sitemap count:** the sitemap has 956 URLs, of which **955 are help pages** (not the ~1,100 estimated above). By section: stocks 351, mutual-funds 186, payments 142, my-account 80, credit 70, us-stocks 43, fds 40, gold 26, wingg 9, onboarding 7, invest-better 1.
  - **Plain GET works:** a plain GET of `/help/mutual-funds/mf-sip/how-to-cancel-my-sip` returned the full answer text in the HTML, so no browser is needed.
  - **robots.txt** (re-read) does not disallow `/help/` or `/pricing`.
  - **Pricing:** `groww.in/pricing` returns the charge numbers in plain HTML: account opening ₹0, brokerage ₹20 or 0.1% per executed order (whichever is lower, minimum ₹5), DP charges, pledge ₹20 per ISIN, 18% GST.
- **Scrape method:** read the sitemap, GET each page politely (one request every 1 to 2 seconds, honest user agent), extract title, breadcrumb and body text, hash the body.
- **What to keep:** URL, title, section (from the path), question and answer text, `content_hash`, `fetched_at`. Help pages are plain content, but check that a plain GET returns the answer text and not an empty page that needs JavaScript.
- **Help Center menu (seen on the pages):** My Tickets, Most Asked, My Account, Stocks F&O & IPO, Payments & Withdrawals, Mutual Funds, FDs, US Stocks. My Account has KYC, Groww Account, Bank Accounts, Others and Referral. **VERIFIED** from page excerpts.
- **URL styles vary.** I saw `/help/my-account/ma-kyc/...`, `/help/my-account/searchable/...`, `/help/payments/payments/...`, `/help/payments-&-withdrawals/...`, `/help/stocks,-f&o-&-ipo/searchable/...`, `/help/brokerage-and-taxes/...` and `/help/complete-setup/...`. Do not hard-code paths. Take the list from the sitemap and group by the menu category on the page.
- **Scope (decided 4 Dec 2026): the pages we need, grown from real gaps.** This replaces the earlier "widened scope".
  1. **Pick topics from real demand:** the themes users raise in Play Store reviews (charges, withdrawals, SIP and autopay, KYC, IPO how-to, login and OTP, statements and tax), plus Groww's "Most Asked" section.
  2. **Take the matching pages from the sitemap**, plus all the pricing pages. Roughly 100 to 150 pages to start. **Estimate:** count on the first sitemap pass.
  3. **Grow from use:** every "not covered" reply to a support-type question goes into a gap log. Each week a person reviews the log and adds the missing help pages.
  - Skip FDs, US Stocks and gold unless a theme needs them. Stock and IPO pages are how-to only, with no market data.
- **Known conflicts and decisions:**
  - Redemption time: articles disagree. Keep `source_priority` and a human-approved canonical explainer.
  - **Withdrawal timing (decided):** Groww help pages on withdrawing from Groww Balance say it takes up to 1 working day to reach the bank account (`/help/my-account/payments/how-do-i-withdraw-money-from-my-groww-account-2` and `/help/my-account/searchable/how-do-i-track-my-withdrawal-request--34`). Another page (`/help/payments/payments/money-has-been-deducted-from-my-groww-balance-but-i-havent-received-it-in-my-bank-account-2`) says amounts under 1 lakh requested between 9:30 AM and 4:00 PM on a business day are credited instantly. **We use "up to 1 working day" and mark the instant-credit page as `source_priority` lower, so it is not cited.** Replies must say "up to 1 working day", not a flat "1 day". **Update 6 Dec 2026 (phase 3):** a third page, "How do I check the withdrawal request in my bank account?" (`/help/payments/payments/how-do-i-check-the-withdrawal-request-in-my-bank-account-1`), says "up to 2 working days… if it has been over 48 hours, check with your bank". Decided: keep "up to 1 working day", which Groww's main withdrawal page and the tracking page both say; the 2-day page is added to `source_excluded` and not cited. Groww's main withdrawal page now also mentions instant withdrawals (under ₹2 lakh, 9:30 AM to 6 PM; above ₹2 lakh up to 24 hours), so the bot can quote that from the main page. The risk runs the safe way: a user may get money faster than we say, not slower. This is about Groww Balance withdrawals, not mutual fund redemptions.

### 2E. Play Store reviews (feedback tier)

- **App id:** `com.nextbillion.groww` (from earlier research).
- **Source (decided):** a fresh fetch every week. No earlier review files (Milestone 2 CSV or older JSON exports) are reused.
- **Method:** the open-source `google-play-scraper` Python library. Reviews come in pages of up to 200, using a continuation token to get the next batch. **VERIFIED** (documentation excerpt).
- **Fields returned:** `reviewId`, `userName`, `userImage`, `content`, `score` (1 to 5), `thumbsUpCount`, `reviewCreatedVersion` (app version), `at` (date), plus developer reply fields. **VERIFIED** from the library docs and third-party descriptions.
- **Keep:** `reviewId`, `content`, `score`, `thumbsUpCount`, `appVersion`, `at`. **Drop `userName` and `userImage` before storing.**
- **Limit:** one guide says the ceiling is your IP address, not your code, "a few hundred requests in". A few thousand recent reviews is plenty for weekly themes.
- **Weekly run:** fetch newest first and stop at the newest review already stored. Skip review ids already stored, so a rerun is safe.
- **Terms:** check Google Play's terms before scraping.
- **Other platforms:** an iOS App Store listing for Groww shows about 113,761 ratings (a third-party tracker), but I did not verify any export route. Skip unless you want it.

**Phase 0 test results (5 Dec 2026, VERIFIED by running it):**

- **Fetch:** `google-play-scraper` 1.2.7 (`lang='en'`, `country='in'`, newest first) returned 3,000 reviews dated 10 Nov to 4 Dec 2026, which is about 875 a week. No blocking. `userName` was dropped at fetch time. The PII redaction found nothing to redact in this sample.
- **Short reviews:** only 771 of the 3,000 have 5 or more words. Most are short praise ("nice app").
- **Hinglish share:** about 40 of the 3,000 are Hinglish (Hindi in Latin script). A few are in Devanagari, Gujarati or Bengali.
- **bge-m3 vector size:** 1,024 dimensions (one test call through the Cloudflare REST API).
- **Clustering quality (bge-m3, cosine similarity):**

  | Test set | Nearest review has the same topic | Mean similarity, same topic vs different topic |
  |---|---|---|
  | 20 Hinglish reviews, 6 topics, labelled by hand | 7 of 20 (chance is about 4) | 0.556 vs 0.518 |
  | 24 English reviews, 6 topics, labelled by keyword | 10 of 24 | 0.528 vs 0.464 |

- **What the results show:**
  - bge-m3 reads Hinglish. For example, "brokerage bahut jayada" landed near "brokerage charges are very high".
  - Topics are only weakly separated, in Hinglish and English alike. Tone counts for more than topic: angry reviews about different problems group together, and "app open nahi ho raha hai" (the app won't open) landed nearest a positive "easy to use" review.
  - Hinglish does a little worse than English, and the English test was the easier one, because its labels came from keywords.
- **Decision:** embeddings alone don't make the themes. They split the reviews into many small groups first, and an LLM step names and merges those groups (see architecture.md, section 10.3, rule 3).

### 2F. Reddit

- Reddit's free API is limited to approved non-commercial use, with a published limit of 100 queries per minute per OAuth client. Several 2026 sources say self-service credentials ended in Nov 2025 and that new access requests closed on 31 Oct 2026. One source also says its terms forbid AI/ML training use. **UNVERIFIED** (these come from third-party articles, and the Reddit pages themselves would not open for the article writers either).
- Scraping Reddit's HTML is a terms-of-service risk.
- **Recommendation:** drop it. The brief says "Every theme traces back to actual Play Store review data", so Play Store alone is enough and is the safer choice.

### 2G. Kaggle, GitHub and Hugging Face datasets (what exists)

| Dataset | What it is | Use |
|---|---|---|
| `InertExpert2911/Mutual_Fund_Data` (GitHub and Kaggle) | Daily-updated Indian mutual fund data, with over 20 million historical NAV records | Cross-check your NAV parser, or bulk history for Core funds. Not citable. |
| `captn3m0/historical-mf-data` (GitHub) | SQLite archive of AMFI NAV history, updated daily | Same. |
| `Na-Rajan/IndianMutualFundsTER` (Hugging Face, Apache-2.0) | TER values by scheme | Cross-check only. Always cite the AMC or AMFI. |
| `app_reviews` and similar (Hugging Face) | Generic app reviews, not Groww | Test the clustering code. |
| Kimola reports | Paid summaries of Groww reviews | Skip. |

No dataset of Groww Play Store reviews or Groww support questions turned up on Kaggle or Hugging Face.

### 2H. SEBI and AMFI investor education (for refusal links)

- **Picked and opened 5 Dec 2026** (each loaded with HTTP 200). Stored in `edu_links`:

| Link | Used when |
|---|---|
| https://www.mutualfundssahihai.com/en/what-is-the-role-of-an-investment-advisor-or-a-mutual-fund-distributor-in-selecting-a-scheme | Advice refusals: "Should I invest?", "Which fund is better?" (AMFI's page on why scheme selection needs an adviser or distributor) |
| https://www.mutualfundssahihai.com/en/what-is-a-mutual-fund | Basic "what is / how does a mutual fund work" questions outside our documents |
| https://investor.sebi.gov.in/personalinvestments.html | General "how should I invest" questions (SEBI's basics: things to consider before investing, asset classes, spotting fraud) |
| https://scores.sebi.gov.in/ | Complaints that need escalation beyond Groww (SEBI's SCORES grievance portal) |
| https://investor.sebi.gov.in/ | General fallback (SEBI's investor education hub) |

- **Not found:** no SEBI or AMFI page specifically on the riskometer, expense ratio or exit load turned up, so none is linked for those. `https://www.amfiindia.com/investor-corner` returned 404 and is not used. The SEBI page reached via "Investment Advisers" is a circulars list, not the register of advisers, so it is not used.

### 2I. Groww pricing pages (Groww platform charges)

These are Groww's own platform charges. They are **not** fund charges (expense ratio and exit load come from the fund house, section 2B and 2C). A question like "what are the charges?" is ambiguous, so the chat should ask which one the user means.

- **Pages seen:** `https://groww.in/pricing`, `https://groww.in/pricing/stocks`, `https://groww.in/pricing/futures-and-options`, and `https://groww.in/p/pricing`. **PARTLY** (search excerpts only).
- **Tabs on the page:** Stocks, Futures & Options, Mutual Funds, Account Opening.
- **What it lists:** account opening and maintenance charges, brokerage per executed order, DP charges, demat/remat, failed demat, pledge, statement requests, KYC modification, other regulatory and statutory charges, and GST on several fees. Values change, so they are not copied into this file. Read them at ingest.
- **Scrape method:** plain GET of each page, extract charge lines (name, segment, amount or rate, unit, condition), keep the full text for search by meaning. Check that a plain GET returns the numbers and not an empty JavaScript shell. If it does not, use a browser fetch.
- **Store:** SQL `platform_charges` (charge name, segment, value, unit, condition, source_url, last_checked) plus vector `help_articles` for the text.
- **Rules:** show the last-checked date in replies. If extraction finds nothing, answer "not covered" and do not guess a number. Third-party charge pages (broker comparison sites) are not allowed as sources.
- **Size:** a handful of pages and about 20 to 60 fact rows. **Estimate**

### 2J. Groww Mutual Fund, Groww's own AMC (optional Extended coverage)

Groww also runs a fund house. This is separate from the Groww app, which distributes many fund houses' schemes. Users of the Groww platform may ask about Groww's own funds.

- **AMFI member page:** `https://www.amfiindia.com/member/63` (Groww Mutual Fund). **VERIFIED** from a search excerpt.
- **Scheme documents are hosted on AMFI's portal**, for example `https://portal.amfiindia.com/spages/14251.pdf` (a Groww Nifty 50 ETF scheme information document dated 19 Oct 2026), `.../14337.pdf` (Groww Nifty Midcap 150 Index Fund) and the statement of additional information `.../sai63.pdf`. These are official and citable. **PARTLY**
- **NAV page:** `https://www.growwmf.in/nav`, named in the scheme documents. Groww funds also appear in the AMFI NAV file, so their NAV is already covered by the Extended NAV lookup.
- **If added:** treat it like the HDFC documents (download PDF, extract text, chunk, extract facts), but as Extended, with fewer facts per scheme. List which schemes after you open the member page. **Decision: your call, not required by the brief.**

### 2K. Groww scheme pages (source for structured fund facts)

- **Role (decided 5 Dec 2026; this replaces "cross-check only" from 4 Dec):** the Groww scheme page is the source of truth, and the cited source, for exit load, minimum SIP and lumpsum, lock-in, benchmark, fund manager, risk level and objective. Its NAV and expense ratio are **not** served. They are compared with AMFI's for the same date, and a mismatch flags the fact.
- **Why:** HDFC's website blocks automated access (2C) and AMFI doesn't publish these facts. Groww is a distributor whose pages show these fields taken from the fund house. The brief's citation rule allows Groww pages.
- **Access (Phase 0, VERIFIED):**
  - A plain GET returns the facts, both on the visible page and in a `__NEXT_DATA__` JSON block (`props.pageProps.mfServerSideData`).
  - robots.txt does not disallow `/mutual-funds/<scheme>`; only `/mutual-funds/filter?*`, `/compare/*` and `/user/` are.
  - No browser needed.
  - Groww's Terms of Use not yet read.
- **Finding the pages:** `https://groww.in/mf-sitemap.xml` (1,998 URLs, 84 HDFC Direct plans). The JSON field `scheme_code` is the AMFI code, so each page is checked against our scheme.
- **All 20 checked (Phase 0, 5 Dec 2026, VERIFIED):**
  - 19 of the original 20 pages loaded, and each AMFI code matched.
  - **HDFC Corporate Bond Fund is not on Groww:** it isn't in the sitemap, and its old URL redirects to HDFC Credit Risk Fund. It was replaced by HDFC Banking and PSU Debt Fund (128629), which loads, matches its AMFI code, and matches AMFI's expense ratio (0.30% base, 0.35% total).
  - The expense ratio matched AMFI's 1 Dec 2026 values exactly for all of them.
  - Exit loads were present for all, including the Liquid Fund's graded daily load and the hybrid funds' "units in excess of 15%" rule.
  - Lock-in was correct: ELSS 3 years, Children's 5 years.
- **Fields to use:** `scheme_code`, `fund_name`, `plan_type`, `scheme_type`, `exit_load`, `historic_exit_loads`, `min_investment_amount`, `min_sip_investment`, `mini_additional_investment`, `lock_in`, `benchmark_name`, `fund_manager`, `description`, `return_stats[0].risk` (current risk level), `nav`, `nav_date`, `expense_ratio`, `base_expense_ratio`.
- **Do not use:**
  - `nfo_risk`: the risk at launch. It said "Moderately High" for Mid Cap, whose current level is "Very High".
  - Returns, ratings, holdings, peer comparisons, return calculators.
  - Any URL slug as an identity: slugs change (`hdfc-mid-cap-opportunities-fund` now redirects to `hdfc-mid-cap-fund`), so store the final URL.
- **Labels that aren't official:** Multi Asset Allocation's `benchmark_name` is "Groww Equity Hybrid", which is not an official benchmark. Flag it and don't serve it.
- **Ignore everything else on the page:** returns, ratings, rankings and comparisons are never read or stored (performance content is out of scope).

---

## 3. What each scrape produces

| Source | Output fields | Goes to |
|---|---|---|
| AMFI NAV | scheme_code, isin_growth, isin_reinvest, scheme_name, plan, option, nav, nav_date, category, amc | SQL `nav_schemes`, `nav_latest` (only the 20 chosen schemes; no daily history) |
| AMFI TER export | scheme_code, plan, base_ter, brokerage_cost, transaction_cost, statutory_levies, total_ter, ter_date, source_url | SQL `fund_facts` |
| Groww scheme pages | scheme_code, fact_type, value, source_url (final URL), as_of, fetched_at | SQL `fund_facts`; Groww NAV and TER to `fact_checks` only |
| Groww help pages | url, title, section, body, content_hash, answer_snippet, fetched_at | Vector `help_articles` |
| Groww pricing pages | charge_name, segment, value, unit, condition, source_url, last_checked | SQL `platform_charges`, plus page text in vector `help_articles` |
| Play Store | review_id, text, score, thumbs_up, app_version, review_date, source | SQL `reviews` |

---

## 4. Size budget (estimates unless marked)

| Data | Size |
|---|---|
| NAV file per day | about 1.5 MB (measured from the fetch) |
| `nav_latest` | about 80 rows: every plan and option (Direct/Regular, Growth/IDCW) of the 20 chosen schemes. The rest of the file is skipped. |
| HDFC chunks, 20 schemes | about 8,000 chunks (about 400 per scheme) |
| Groww help pages | roughly 100 to 150 to start (estimate), out of about 1,100 in the full help section. Grows from the gap log. Count on the first sitemap pass. |
| Groww pricing pages | a handful of pages, about 20 to 60 fact rows (estimate) |
| Vectors (bge-m3, 1,024 dimensions, about 4 KB each; roughly 10,000 vectors) | about 40 to 50 MB |
| Reviews | thousands of rows, a few MB |
| Total database | well under 100 MB |

---

## 5. Cleaning and normalising

1. Redact PII before saving. Drop reviewer names and images.
2. Detect the NAV file columns from the header. Track category and AMC from heading lines. Skip blank lines. Treat `-` as null. Flag NAV of 0.
3. Normalise fund names (lowercase, strip punctuation) and keep aliases for typos.
4. Map plan and option: Direct or Regular, Growth or IDCW.
5. Chunk PDFs at 200 to 300 tokens with an 80-token overlap (a starting value, tuned by the retrieval evaluation), keeping page numbers.
6. Hash Groww help bodies so unchanged pages are skipped on re-crawl.
7. Always store `source_url` and `last_checked`. Show "as on" for TER and NAV dates.

---

## 6. Rules and risks

- Citable tier is only AMFI, HDFC, SEBI and Groww. Everything from Kaggle, Hugging Face, GitHub and review platforms is non-citable.
- Be polite when crawling: low rate, honest user agent, cache files, use conditional requests where supported.
- Read terms of use for Groww and Google Play. robots.txt only says what crawlers may do, not what is legally allowed.
- No PII enters storage, logs or agent state.

---


**Terms of use (read 5 Dec 2026) and the decision**

| Source | What the terms say | Decision |
|---|---|---|
| Google Play | Google's terms ban "using automated means to access content … in violation of the machine-readable instructions on our web pages (for example, robots.txt)". Play's robots.txt disallows `/_` and `/store/getreviews`; `google-play-scraper` calls `/_/PlayStoreUi/data/batchexecute`. | Scrape and store Play Store reviews (decided 5 Dec 2026), as in Milestone 2. Non-commercial project. |
| Groww | No copying or entering content "into a database … except … for Your own personal, internal, non-commercial use", and no republishing without authorisation. | Use Groww and other public URLs, and store the pages (decided 5 Dec 2026). Non-commercial project. |
| AMFI | Use is "for your personal and non-commercial use only"; links only to the home page; no framing. | Used for NAV and TER in a non-commercial project, credited. |
| HDFC | Could not be read (the site blocks automated requests). | Not used (HDFC URLs are not required). |

**Safeguards we keep anyway:** small volumes with a 1 to 2 second gap between requests; non-commercial use only; every answer credits and links its source; raw scraped data stays in the database and the gitignored `data/` folder and is never published; only redacted review text is kept, never names.

## 7. Open items and first-hour dry run

- [x] Choose the 20 mutual fund schemes in scope (done 5 Dec 2026; see architecture.md section 4).
- [x] Decide on HDFC documents. (Decided 5 Dec 2026: HDFC URLs are not required. Not used; see 2C.)
- [x] Run the first Play Store fetch and check the fields returned. (Done 5 Dec 2026: 3,000 reviews; see 2E.)
- [x] Confirm the bge-m3 vector size and test it on Hinglish reviews. (Done 5 Dec 2026: 1,024 dimensions; clustering is weak on short reviews; see 2E.)
- [x] Download `NAVAll.txt` once and confirm the column count (6 or 8) and file size. (Done 5 Dec 2026: 8 columns, 1,534,904 bytes, 583 HDFC rows.)
- [x] Check how the HDFC KIM and SID pages load. (Done 5 Dec 2026: hdfcfund.com returns 403 to every automated request; SEBI's copies are from Nov 2024; AMFI has none. HDFC URLs are not required; see 2C.)
- [x] Check the TER columns after the base-expense-ratio change. (Done 5 Dec 2026: HDFC's file is blocked; AMFI's TER export used instead, columns listed in 2B.)
- [x] Fetch the full Groww support sitemap and count `/help/` URLs. (Done 5 Dec 2026: 955; see 2D.)
- [x] Open one Groww help page with a plain GET and confirm the answer text is in the HTML. (Done 5 Dec 2026: yes.)
- [x] Pick the SEBI and AMFI education links. (Done 5 Dec 2026; see 2H.)
- [x] Open `groww.in/pricing` with a plain GET and check the charge numbers are in the HTML. (Done 5 Dec 2026: yes; see 2D.)
- [x] Count `/help/` URLs by section in the sitemap. (Done 5 Dec 2026; see 2D.)
- [ ] Confirm the three withdrawal pages still say what section 2D says (at help ingestion, phase 2).
- [x] Decide whether to include Groww Mutual Fund schemes. (No: all 20 funds are HDFC.)
- [x] Check that Groww scheme pages return the fund facts in plain HTML and that robots.txt allows them. (Done 5 Dec 2026 for all 20; see 2K.)
- [x] Read the terms of use of Google Play, Groww and AMFI. (Done 5 Dec 2026; see section 6. Decided to scrape and store Play Store reviews and Groww pages for this non-commercial project.)
- [x] Check the year on the AMFI TER page. (Done 5 Dec 2026: "Regulations, 2026"; see 2B.)
- [ ] Compare today's NAV date in the AMFI file with what the Groww app shows for one fund.
- [x] Decide reply approval, fund scope and extra sources. (Decided 4 Dec 2026: instant replies, 20 HDFC funds, other official sources allowed.)

---

## 8. Sources used

- AMFI NAV file: https://portal.amfiindia.com/spages/NAVAll.txt
- AMFI NAV download page: https://www.amfiindia.com/net-asset-value/nav-download
- AMFI TER page: https://www.amfiindia.com/ter-of-mf-schemes
- HDFC KIM list: https://www.hdfcfund.com/mutual-funds/fund-documents/kim
- HDFC SID list: https://www.hdfcfund.com/mutual-funds/fund-documents/sid
- HDFC TER reports: https://www.hdfcfund.com/statutory-disclosure/total-expense-ratio-of-mutual-fund-schemes/reports
- HDFC TER notices: https://www.hdfcfund.com/statutory-disclosure/total-expense-ratio-of-mutual-fund-schemes/notices
- Groww robots.txt: https://groww.in/robots.txt
- Groww support sitemap: https://groww.in/support-sitemap.xml
- google-play-scraper: https://github.com/JoMingyu/google-play-scraper
- Mutual fund NAV dataset (GitHub): https://github.com/InertExpert2911/Mutual_Fund_Data
- Historical NAV archive (GitHub): https://github.com/captn3m0/historical-mf-data
- TER dataset (Hugging Face): https://huggingface.co/datasets/Na-Rajan/IndianMutualFundsTER
- amfipy (AMFI client library): https://pypi.org/project/amfipy/
- Groww pricing: https://groww.in/pricing, https://groww.in/pricing/stocks, https://groww.in/pricing/futures-and-options
- Groww help, withdrawals: https://groww.in/help/my-account/payments/how-do-i-withdraw-money-from-my-groww-account-2 and https://groww.in/help/my-account/searchable/how-do-i-track-my-withdrawal-request--34
- Groww help, instant-credit page (not used): https://groww.in/help/payments/payments/money-has-been-deducted-from-my-groww-balance-but-i-havent-received-it-in-my-bank-account-2
- Groww help, menu and KYC: https://groww.in/help/my-account/ma-kyc/how-can-i-get-my-full-kyc-done
- Groww Mutual Fund on AMFI: https://www.amfiindia.com/member/63 and https://portal.amfiindia.com/spages/sai63.pdf
- Groww Mutual Fund NAV page: https://www.growwmf.in/nav
