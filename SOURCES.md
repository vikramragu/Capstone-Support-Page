# Source manifest

Every official URL the Investment Support Desk uses: **202 URLs**, all public pages from AMFI, SEBI, Groww and Google Play. Exported from the live database on 19 Dec 2026; the jobs refresh them on Railway (see [docs/deployment.md](docs/deployment.md)).

Every reply cites exactly one of these URLs. A reply may only cite an allowed official domain (`amfiindia.com`, `mutualfundssahihai.com`, `sebi.gov.in`, `groww.in`); the Reviewer Agent's code checks fail any other link.

| Group | URLs | Used for |
|---|---|---|
| [AMFI](#1-amfi-official-fund-data) | 4 | Expense ratios (TER) and NAVs, the source of truth for fund numbers |
| [Groww fund pages](#2-groww-scheme-pages-20-hdfc-funds) | 20 | Exit load, minimum SIP and lump sum, lock-in, risk, benchmark, fund manager, overview of the 20 HDFC funds |
| [Groww pricing](#3-groww-pricing-pages) | 3 | Brokerage and other Groww charges |
| [Groww help pages](#4-groww-help-pages) | 168 | How-to answers (SIP, redemption, withdrawals, KYC, payments, account) |
| [Education links](#5-education-links-for-refusals) | 5 | The one link in every refusal (advice, comparison, returns) |
| [Weekly loop and discovery](#6-weekly-loop-and-discovery) | 2 | Play Store reviews; the Groww help sitemap that lists help pages |

## 1. AMFI (official fund data)

| URL | What it gives | Job |
|---|---|---|
| https://www.amfiindia.com/ter-of-mf-schemes | Total expense ratio of each scheme (cited in replies) | `jobs.ter`, weekly |
| https://www.amfiindia.com/api (`populate-ter-month`, `populate-te-rdata-revised`) | The TER data behind that page, read as files | `jobs.ter`, weekly |
| https://www.amfiindia.com/net-asset-value/nav-download | Daily NAV (cited in replies) | `jobs.nav`, by hand |
| https://portal.amfiindia.com/spages/NAVAll.txt | The NAV file behind that page | `jobs.nav`, by hand |

Groww's numbers are cross-checked against AMFI; a mismatch is flagged for staff instead of being answered.

## 2. Groww scheme pages (20 HDFC funds)

| Fund | Category | AMFI code | URL |
|---|---|---|---|
| HDFC Banking and PSU Debt Fund | Debt: Banking and PSU | 128629 | https://groww.in/mutual-funds/hdfc-banking-and-psu-debt-fund-direct-growth |
| HDFC Liquid Fund | Debt: Liquid | 119091 | https://groww.in/mutual-funds/hdfc-liquid-fund-direct-growth |
| HDFC Overnight Fund | Debt: Overnight | 119110 | https://groww.in/mutual-funds/hdfc-overnight-fund-direct-growth |
| HDFC Short Term Fund | Debt: Short Term | 119016 | https://groww.in/mutual-funds/hdfc-short-term-fund-direct-plan-growth |
| HDFC ELSS Tax Saver Fund | Equity: ELSS (lock-in) | 119060 | https://groww.in/mutual-funds/hdfc-elss-tax-saver-fund-direct-plan-growth |
| HDFC Flexi Cap Fund | Equity: Flexi Cap | 118955 | https://groww.in/mutual-funds/hdfc-equity-fund-direct-growth |
| HDFC Focused Fund | Equity: Focused | 118950 | https://groww.in/mutual-funds/hdfc-focused-fund-direct-growth |
| HDFC Large & Mid Cap Fund | Equity: Large & Mid Cap | 130498 | https://groww.in/mutual-funds/hdfc-large-mid-cap-fund-direct-growth |
| HDFC Large Cap Fund | Equity: Large Cap | 119018 | https://groww.in/mutual-funds/hdfc-large-cap-fund-direct-growth |
| HDFC Mid Cap Fund | Equity: Mid Cap | 118989 | https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth |
| HDFC Multi Cap Fund | Equity: Multi Cap | 149368 | https://groww.in/mutual-funds/hdfc-multi-cap-fund-direct-growth |
| HDFC Small Cap Fund | Equity: Small Cap | 130503 | https://groww.in/mutual-funds/hdfc-small-cap-fund-direct-growth |
| HDFC Value Fund | Equity: Value | 118935 | https://groww.in/mutual-funds/hdfc-value-fund-direct-plan-growth |
| HDFC Aggressive Hybrid Fund | Hybrid: Aggressive | 119062 | https://groww.in/mutual-funds/hdfc-aggressive-hybrid-fund-direct-plan-growth |
| HDFC Arbitrage Fund | Hybrid: Arbitrage | 129052 | https://groww.in/mutual-funds/hdfc-arbitrage-fund-direct-growth |
| HDFC Balanced Advantage Fund | Hybrid: Balanced Advantage | 118968 | https://groww.in/mutual-funds/hdfc-balanced-advantage-fund-direct-growth |
| HDFC Multi Asset Allocation Fund | Hybrid: Multi Asset | 119131 | https://groww.in/mutual-funds/hdfc-multi-asset-allocation-fund-direct-growth |
| HDFC BSE Sensex Index Fund | Index fund | 119065 | https://groww.in/mutual-funds/hdfc-bse-sensex-index-fund-direct-growth |
| HDFC Nifty 50 Index Fund | Index fund | 119063 | https://groww.in/mutual-funds/hdfc-nifty-50-index-fund-direct-growth |
| HDFC Children's Fund | Solution Oriented: Children's (lock-in) | 119066 | https://groww.in/mutual-funds/hdfc-children%27s-fund-direct-plan |

All are the Direct Plan, Growth Option. Read weekly by `jobs.groww_facts`.

## 3. Groww pricing pages

| Segment | URL | Charges stored |
|---|---|---|
| Futures and options | https://groww.in/pricing/futures-and-options | 36 |
| Mutual funds | https://groww.in/pricing/mutual-funds | 9 |
| Stocks | https://groww.in/pricing | 29 |

Read weekly by `jobs.pricing`.

## 4. Groww help pages

168 pages, chosen from Groww's support sitemap for the topics investors ask about, split into chunks and searched by meaning (bge-m3 embeddings in Qdrant). Read weekly by `jobs.help_pages`.

### Mutual funds (60)

| Page | URL |
|---|---|
| Are there any charges for withdrawing/redeeming? | https://groww.in/help/mutual-funds/order/are-there-any-charges-for-withdrawing-redeeming |
| Autopay request failed & my primary account is having insufficient balance, how can i pay for my upcoming SIPs? | https://groww.in/help/mutual-funds/mf-sip/autopay-request-failed---my-primary-account-is-having-insufficient-balance--how-can-i-pay-for-my-upcoming-sips--67 |
| Can I switch from one fund house to another fund house? | https://groww.in/help/mutual-funds/switch-to-direct/can-i-switch-from-one-fund-house-to-another-fund-house--52 |
| Can I use Groww balance to pay for my SIPs or Mutual funds orders? | https://groww.in/help/mutual-funds/mf-sip/can-i-use-groww-balance-to-pay-for-my-sips-or-mutual-funds-orders--38 |
| Can I withdraw/redeem my investments any time? | https://groww.in/help/mutual-funds/order/can-i-withdraw-redeem-my-investments-any-time |
| Can I withdraw/redeem on weekends and holidays? | https://groww.in/help/mutual-funds/discoverable/can-i-withdraw-redeem-on-weekends-and-holidays |
| How can I cancel an ongoing SIP? | https://groww.in/help/mutual-funds/mf-sip/how-to-cancel-my-sip |
| How can I change my SIP date or amount? | https://groww.in/help/mutual-funds/mf-sip/how-to-change-sip-date-or-amount |
| How can I select a time period for SIP? | https://groww.in/help/mutual-funds/mf-sip/how-to-select-a-time-period-for-sip--88 |
| How can I start a SIP on Groww? | https://groww.in/help/mutual-funds/mf-sip/how-to-start-a-sip-on-groww |
| How can I switch from regular fund to direct fund on Groww? | https://groww.in/help/mutual-funds/switch-to-direct/how-can-i-switch-from-regular-fund-to-direct-fund-on-groww--30 |
| How do I change my primary bank account in Groww and set up a new AutoPay? | https://groww.in/help/mutual-funds/mf-autopay/how-to-change-my-primary-bank-account---set-up-new-auto-pay--62 |
| How do I change the AutoPay or bank for my SIP on Groww? | https://groww.in/help/mutual-funds/mf-sip/how-to-change-autopay---bank-for-sip-on-groww--38 |
| How do I import my external mutual fund investments? | https://groww.in/help/mutual-funds/mf-dashboard/how-do-i-import-my-external-mutual-fund-investments-1 |
| How do I pay a missed SIP installment? | https://groww.in/help/mutual-funds/mf-sip/how-do-i-pay-for-a-missed-installment-3 |
| How do I pay for my SIP installment if the autopay debit has failed? | https://groww.in/help/mutual-funds/mf-sip/how-do-i-pay-for-my-sip-installment-if-the-autopay-debit-has-failed--40 |
| How do I pay for SIPs in bulk? | https://groww.in/help/mutual-funds/mf-others/how-to-pay-for-sips-in-bulk--39 |
| How do I set up AutoPay? | https://groww.in/help/mutual-funds/mf-autopay/how-to-set-up-autopay--45 |
| How do I start a lumpsum (one-time) investment on Groww? | https://groww.in/help/mutual-funds/mf-others/how-to-start-lumpsum--one-time--on-groww--40 |
| How do I withdraw or redeem from a mutual fund? | https://groww.in/help/mutual-funds/order/how-to-withdraw-redeem-4 |
| How do monthly installments get paid automatically? | https://groww.in/help/mutual-funds/mf-sip/how-do-monthly-installments-get-paid-automatically |
| How long does it take to process a redeem order? | https://groww.in/help/mutual-funds/order/how-long-does-it-take-to-process-a-redeem-order--87 |
| How long will it take for my redeem amount to reflect in my bank account? | https://groww.in/help/mutual-funds/order/how-long-will-it-take-for-my-redeem-amount-to-reflect-in-my-bank-account-groww-balance--16 |
| How to add AutoPay using OTP for my SIPs? | https://groww.in/help/mutual-funds/mf-autopay/how-to-add-autopay-using-otp-for-my-sips-1 |
| How to skip an SIP installment? | https://groww.in/help/mutual-funds/mf-sip/how-to-skip-an-sip-instalment--79 |
| I am unable to withdraw/redeem. | https://groww.in/help/mutual-funds/order/i-am-unable-to-withdraw-redeem-3 |
| I got less money than I withdrew/redeemed. | https://groww.in/help/mutual-funds/order/i-got-less-money-than-i-withdrew-redeemed--73 |
| I received a notification from the mutual fund company saying my withdraw/redeem request is rejected. | https://groww.in/help/mutual-funds/order/i-received-a-notification-from-the-mutual-fund-company-saying-my-withdraw-redeem-request-is-rejected |
| Is there any limit for withdraw/redemption amount? | https://groww.in/help/mutual-funds/order/is-there-any-limit-for-withdraw-redemption-amount |
| My latest SIP installment is not showing up. | https://groww.in/help/mutual-funds/mf-dashboard/my-latest-sip-installment-is-not-showing-up- |
| My mutual funds NAV is not updated. | https://groww.in/help/mutual-funds/mf-dashboard/my-mutual-funds-nav-is-not-updated |
| My redemption has been completed but the amount has not been credited. Why? | https://groww.in/help/mutual-funds/order/redeem-is-completed-but-amount-has-not-been-credited-6 |
| My withdraw/redeem order is stuck in new state. Why? | https://groww.in/help/mutual-funds/searchable/my-withdraw-redeem-order-is-stuck-in-new-state-why |
| NFO was called off. When will I get my money back? | https://groww.in/help/mutual-funds/mf-others/nfo-was-called-off-when-do-i-get-my-money-back |
| On Switching, will I be eligible for capital gain tax? | https://groww.in/help/mutual-funds/switch-to-direct/on-switching--will-i-be-eligible-for-capital-gain-tax--62 |
| SIP installment was deducted but the order is not reflected on the dashboard. | https://groww.in/help/mutual-funds/mf-sip/sip-installment-was-deducted-but-the-order-is-not-reflected-on-the-dashboard |
| What are ECS charges? | https://groww.in/help/mutual-funds/mf-autopay/what-are-ecs-charges--96 |
| What are the charges to switch from regular to direct | https://groww.in/help/mutual-funds/switch-to-direct/what-are-the-charges-to-switch-from-regular-to-direct-84 |
| What happens if I pay after date shown on pending SIP? | https://groww.in/help/mutual-funds/mf-dashboard/what-happens-if-i-pay-after-date-shown-on-pending-sip--42 |
| What is NFO? | https://groww.in/help/mutual-funds/mf-others/what-is-nfo-1 |
| What is switch? Why should I switch to direct? | https://groww.in/help/mutual-funds/switch-to-direct/what-is-switch--why-should-i-switch-to-direct--17 |
| What is the exit load on redeeming before 1 week? | https://groww.in/help/mutual-funds/discoverable/what-is-the-exit-load-on-redeeming-before-1-week |
| What is the maximum period for which I can skip my SIP installments? | https://groww.in/help/mutual-funds/mf-sip/what-is-the-maximum-period-for-which-i-can-skip-my-sip-installments--63 |
| What to do if I am unable to print the AutoPay document? | https://groww.in/help/mutual-funds/mf-autopay/i-am-unable-to-print-autopay-document-1 |
| What will happen to my ongoing SIPs for the regular switch-out fund? | https://groww.in/help/mutual-funds/switch-to-direct/what-will-happen-to-my-ongoing-sips-for-the-regular-switch-out-fund--94 |
| When will my redeem request will get processed? | https://groww.in/help/mutual-funds/order/when-will-my-redeem-request-will-get-processed-1 |
| When will my switch be completed? | https://groww.in/help/mutual-funds/switch-to-direct/when-will-my-switch-be-completed--23 |
| When withdrawing/redeeming which day's NAV will be applicable? | https://groww.in/help/mutual-funds/order/when-withdrawing-redeeming-which-days-nav-will-be-applicable-1 |
| Why am I not receiving an OTP while processing Groww mandate via OTP? | https://groww.in/help/mutual-funds/mf-autopay/why-am-i-not-receiving-an-otp-while-processing-groww-mandate-via-otp--25 |
| Why can't I set up AutoPay using OTP? | https://groww.in/help/mutual-funds/mf-autopay/i-am-unable-to-set-up-autopay-via-otp-27 |
| Why can’t I remove my exit load & confirm the switch? | https://groww.in/help/mutual-funds/switch-to-direct/why-can-t-i-remove-my-exit-load---confirm-the-switch--68 |
| Why did my units reduce after the switch order is complete? | https://groww.in/help/mutual-funds/switch-to-direct/why-did-my-units-reduce-after-the-switch-order-is-complete--13 |
| Why did withdrawal to my bank fail? | https://groww.in/help/mutual-funds/order/why-did-withdrawal-to-my-bank-fail--73 |
| Why I am not able to redeem to Groww Balance? | https://groww.in/help/mutual-funds/mf-dashboard/why-i-am-not-able-to-redeem-to-groww-balance--15 |
| Why I am not getting Groww balance as a option to pay for my funds ? | https://groww.in/help/mutual-funds/mf-dashboard/why-i-am-not-getting-groww-balance-as-a-option-to-pay-for-my-funds---96 |
| Why is money not getting deducted automatically from Groww Balance for upcoming SIP ? | https://groww.in/help/mutual-funds/mf-dashboard/why-is-money-not-getting-deducted-automatically-from-groww-balance-for-upcoming-sip---40 |
| Why is my NFO order still pending? | https://groww.in/help/mutual-funds/mf-others/my-nfo-order-is-not-yet-completed |
| Why is my SIP installment skipping the 1st month? | https://groww.in/help/mutual-funds/mf-sip/why-is-my-sip-installment-skipping-the-1st-month |
| Will I be able to withdraw/redeem my imported investments? | https://groww.in/help/mutual-funds/order/will-i-be-able-to-withdraw-redeem-my-imported-investments-1 |
| Will I be charged for cancelling my SIP? | https://groww.in/help/mutual-funds/sip/will-i-be-charged-for-cancelling-my-sip--37 |

### Payments (23)

| Page | URL |
|---|---|
| Apart from brokerage, what fees am I charged? | https://groww.in/help/payments/payments-charges/apart-from-brokerage--what-fees-am-i-charged--93 |
| Can I add money using my debit card, credit card, or wallet? | https://groww.in/help/payments/deposit/can-i-add-money-through-my-debit-card-credit-card-wallet--31 |
| Can I change which account my money is redeemed to? | https://groww.in/help/payments/discoverable/can-i-change-which-account-my-money-is-redeemed-to-2 |
| Can I withdraw the cashback to my bank account? | https://groww.in/help/payments/discoverable/can-i-withdraw-the-cashback-to-my-bank-account--85 |
| How can I download my ledger report? | https://groww.in/help/payments/groww-balance/1--where-can-i-download-my-ledger-report--57 |
| How do I add or transfer money to my Groww Balance? | https://groww.in/help/payments/deposit/how-do-i-add-transfer-money-to-groww-balance--13 |
| I received an email/SMS that my withdrawal request was rejected. | https://groww.in/help/payments/payments/i-received-an-email-sms-that-my-withdrawal-request-was-rejected |
| I received only a part of my last withdrawal. | https://groww.in/help/payments/payments/i-received-only-a-part-of-my-last-withdrawal |
| I want to change my bank account for withdrawal. | https://groww.in/help/payments/payments/i-want-to-change-my-bank-account-for-withdrawal-1 |
| I'm not able to withdraw the money I added to my Groww Balance. Why? | https://groww.in/help/payments/payments/i-am-not-able-to-withdraw-the-money-added-to-my-groww-balance-17 |
| What fees does Groww charge? | https://groww.in/help/payments/payments-charges/what-fees-does-groww-charge--58 |
| What is Refund to bank? | https://groww.in/help/payments/groww-balance/1--what-is-quarterly-refund--monthly-refund--74 |
| What is the Opening Groww Balance? | https://groww.in/help/payments/groww-balance/what-is-closing-balance--61 |
| When will I get the redeemed amount? | https://groww.in/help/payments/payments/when-will-i-get-the-redeemed-amount |
| Where can I see the fees I’ve been charged? | https://groww.in/help/payments/payments-charges/where-can-i-see-the-fees-i-ve-been-charged--43 |
| Which account will my money be redeemed to? | https://groww.in/help/payments/discoverable/which-account-will-my-money-be-redeemed-to-2 |
| Why am I not able to withdraw the funds from Groww Balance after F&O transaction? | https://groww.in/help/payments/payments/why-i-m-not-able-to-withdraw-the-funds--85 |
| Why do I have negative balance? | https://groww.in/help/payments/groww-balance/why-do-i-have-negative-balance--67 |
| Why is my 'Available to Invest' not the same as my 'Available to Withdraw'? | https://groww.in/help/payments/payments/why-is-my-available-to-invest-not-the-same-as-my-available-to-withdraw-1 |
| Why is my balance available to invest changing even when I’m not placing orders? | https://groww.in/help/payments/groww-balance/why-is-my-balance-available-to-invest-changing-even-when-i-m-not-placing-orders--43 |
| Why is my brokerage more than 20 rupees? | https://groww.in/help/payments/payments-charges/why-is-my-brokerage-more-than-20-rupees--71 |
| Why was my withdrawal request rejected? | https://groww.in/help/payments/payments/why-was-my-withdrawal-request-rejected--17 |
| Why was my withdrawal request reversed after receiving successful confirmation? | https://groww.in/help/payments/payments/why-was-my-withdrawal-request-reversed-after-receiving-successful-confirmation--54 |

### My account (36)

| Page | URL |
|---|---|
| Are there any charges for Mandates? | https://groww.in/help/my-account/ma-bank-accounts/are-there-any-charges-for-mandates--18 |
| Do you charge for processing KYC? | https://groww.in/help/my-account/ma-kyc/do-you-charge-for-processing-kyc |
| How do I add a nominee on Groww? | https://groww.in/help/my-account/ma-account-details/how-to-add-nominee-on-groww--43 |
| How do I check if my PAN is linked to my Aadhaar? | https://groww.in/help/my-account/ma-others/how-do-i-check-if-my-pan-is-linked-to-my-aadhaar--29 |
| How do I check my withdrawal request? | https://groww.in/help/my-account/searchable/how-do-i-track-my-withdrawal-request--34 |
| How do I withdraw money from my Groww account? | https://groww.in/help/my-account/payments/how-do-i-withdraw-money-from-my-groww-account-2 |
| How long does it usually take for my PAN to get linked with Aadhaar after I have completed the process? | https://groww.in/help/my-account/ma-others/how-long-does-it-usually-take-for-my-pan-to-get-linked-with-aadhaar-after-i-have-completed-the-process--16 |
| How to change email address? | https://groww.in/help/my-account/ma-account-details/how-to-change-email-address--60 |
| How to change Groww PIN? | https://groww.in/help/my-account/ma-account-details/how-to-change-groww-pin |
| How to change name on Groww? | https://groww.in/help/my-account/ma-account-details/how-to-change-name-on-groww |
| How to change password on Groww? | https://groww.in/help/my-account/ma-account-details/how-to-change-password-on-groww |
| How to complete my account creation? | https://groww.in/help/my-account/ma-kyc/how-to-complete-my-account-creation |
| I am getting logged out very often. | https://groww.in/help/my-account/ma-others/i-am-getting-logged-out-very-often |
| I am unable to login to Groww. | https://groww.in/help/my-account/ma-others/i-am-unable-to-login-to-groww |
| I don't have a PAN card. Can I invest? | https://groww.in/help/my-account/ma-kyc/i-dont-have-a-pan-card-can-i-invest-1 |
| I forgot my password, what to do? | https://groww.in/help/my-account/ma-account-details/i-forgot-my-password--what-to-do--82 |
| I noticed suspicious activity on my account. | https://groww.in/help/my-account/ma-account-details/i-noticed-suspicious-activity-on-my-account--64 |
| I've verified my contact details via OTP, yet I can't trade. Why? | https://groww.in/help/my-account/account-frozen/i-ve-verified-my-contact-details-via-otp--yet-i-can-t-trade--why--45 |
| What does AutoPay/Mandate limit mean? | https://groww.in/help/my-account/ma-bank-accounts/what-does-autopay-mandate-limit-mean--49 |
| What is the process to get PAN and Aadhaar linked? | https://groww.in/help/my-account/ma-others/what-is-the-process-to-get-pan-and-aadhaar-linked--52 |
| What payment methods are supported on Groww? | https://groww.in/help/my-account/ma-bank-accounts/what-payment-methods-are-supported-on-groww-2 |
| What to do if contact details on the verification page is entered incorrectly or invalid? | https://groww.in/help/my-account/account-frozen/what-to-do-if-contact-details-on-the-verification-page-entered-incorrectly-or-invalid--43 |
| Where can I get the contract note? | https://groww.in/help/my-account/ma-others/where-can-i-get-the-contract-note |
| Where can I get the Profit/Loss statement for tax? | https://groww.in/help/my-account/ma-others/where-can-i-get-the-profit-loss-statement-for-tax |
| Where can I get the tax proof for section 80C? | https://groww.in/help/my-account/ma-others/where-can-i-get-the-tax-proof-for-section-80c |
| Where can I get the transaction history? | https://groww.in/help/my-account/ma-others/where-can-i-get-the-transaction-history |
| While trying for PAN-Aadhaar linking, I get a message that the authentication has failed. What should I do? | https://groww.in/help/my-account/ma-others/while-trying-for-pan-aadhaar-linking--i-get-a-message-that-the-authentication-has-failed--what-should-i-do--87 |
| Why am I asked to download app when I signup on web? | https://groww.in/help/my-account/ma-account-details/why-am-i-asked-to-download-app-when-i-signup-on-web--29 |
| Why am I asked to pay Rs1 for bank verification? | https://groww.in/help/my-account/ma-bank-accounts/why-am-i-asked-to-pay-rs1-for-bank-verification--13 |
| Why am I being asked to link my Aadhaar and PAN? | https://groww.in/help/my-account/ma-others/why-am-i-being-asked-to-link-my-aadhaar-and-pan--43 |
| Why am I being charged a fee while linking Aadhar and PAN? | https://groww.in/help/my-account/ma-others/why-am-i-being-charged-a-fee-while-linking-aadhar-and-pan--36 |
| Why am I not able to place orders even though my Aadhaar and PAN are linked? | https://groww.in/help/my-account/ma-others/why-am-i-not-able-to-place-orders-even-though-my-aadhaar-and-pan-are-linked--55 |
| Why am I seeing an in-app notification/message saying that my Aadhaar and PAN are not linked when I have already linked my PAN and Aadhaar? | https://groww.in/help/my-account/ma-others/why-am-i-seeing-an-in-app-notification-message-saying-that-my-aadhaar-and-pan-are-not-linked-when-i-have-already-linked-my-pan-and-aadhaar--21 |
| Why am I unable to withdraw the amount in 'Balance Available'? | https://groww.in/help/my-account/payments/why-am-i-unable-to-withdraw-the-amount-in--available-to-invest---94 |
| Why does Groww not support Rediffmail email IDs? | https://groww.in/help/my-account/ma-account-details/why-does-groww-not-support-rediffmail-email-ids--90 |
| Why should I verify my contact details? | https://groww.in/help/my-account/account-frozen/why-should-i-verify-my-contact-details--92 |

### Stocks (49)

| Page | URL |
|---|---|
| Can I apply as a retail (regular) investor after I have applied as an HNI? | https://groww.in/help/stocks/sx-ipo/can-i-apply-as-a-retail--regular--investor-after-i-have-applied-as-an-hni--40 |
| Can I apply as HNI after I have applied as a retail (regular) investor? | https://groww.in/help/stocks/sx-ipo/can-i-apply-as-hni-after-i-have-applied-as-a-retail--regular--investor--88 |
| Can I apply for same IPO on multiple platforms? | https://groww.in/help/stocks/sx-ipo/can-i-apply-for-an-ipo-on-multiple-platforms |
| Can I use my Groww Balance for IPO application? | https://groww.in/help/stocks/sx-ipo/can-i-use-my-groww-balance-or-net-banking-for-ipo-application |
| Does pre-apply increase my chances of successful allotment? | https://groww.in/help/stocks/sx-ipo/does-pre-apply-increase-my-chances-of-successful-allotment--18 |
| How can I access my stocks P&L report? | https://groww.in/help/stocks/sx-reports/how-can-i-access-my-stocks-p%26l-report |
| How can I cancel my HNI application? | https://groww.in/help/stocks/sx-ipo/how-can-i-cancel-my-hni-application--47 |
| How can I find the IPO mandate on my UPI app? | https://groww.in/help/stocks/sx-ipo/how-can-i-find-the-ipo-mandate-on-my-upi-app |
| How can I invest in an IPO? | https://groww.in/help/stocks/sx-ipo/how-to-invest-in-ipo |
| How can I place large orders for F&O in Groww? | https://groww.in/help/stocks/sx-pricing/how-can-i-place-large-orders-for-options-in-groww--39 |
| How many bids can I place? | https://groww.in/help/stocks/sx-ipo/how-many-bids-can-i-place |
| How much GST is charged? | https://groww.in/help/stocks/sx-pricing/how-much-gst-is-charged--33 |
| How to place IPO application via ASBA? | https://groww.in/help/stocks/sx-ipo/how-to-place-ipo-application-via-asba |
| I accepted UPI mandate request but my application status is not updated on Groww. | https://groww.in/help/stocks/sx-ipo/my-ipo-application-status-is-not-updated-on-groww |
| I am not able to reapply for the IPO after cancelling my order. | https://groww.in/help/stocks/sx-ipo/i-am-not-able-to-reapply-for-the-ipo-after-cancelling-my-order |
| I can't find my UPI handle in the dropdown. | https://groww.in/help/stocks/sx-ipo/i-cant-find-my-upi-handle-in-the-dropdown |
| I did not get IPO allotment and my money is still blocked. | https://groww.in/help/stocks/sx-ipo/i-did-not-get-an-ipo-allotment-when-will-my-amount-get-unblocked |
| I got IPO allotment but I cannot see the shares on Groww. | https://groww.in/help/stocks/sx-ipo/shares-have-been-allocated-to-me-but-they-are-not-visible-in-my-holdings |
| I have cancelled my IPO order. When will my amount get unblocked? | https://groww.in/help/stocks/sx-ipo/i-canceled-my-order-when-will-my-amount-get-unblocked |
| I have not received a UPI mandate request till now. What should I do? | https://groww.in/help/stocks/sx-ipo/i-have-not-received-a-upi-mandate-request-till-now-what-should-i-do |
| I’m not able to apply as HNI | https://groww.in/help/stocks/sx-ipo/i-m-not-able-to-apply-as-hni-15 |
| The UPI mandate request failed on my UPI app. What should I do? | https://groww.in/help/stocks/sx-ipo/the-upi-mandate-request-failed-on-my-upi-app-what-should-i-do |
| What amount will be blocked if I place more than 1 bid? | https://groww.in/help/stocks/sx-ipo/what-amount-will-be-blocked-if-i-place-more-than-1-bid |
| What are account maintainance charges? | https://groww.in/help/stocks/sx-pricing/what-are-account-maintainance-charges |
| What are account opening charges? | https://groww.in/help/stocks/sx-pricing/what-are-account-opening-charges |
| What are intraday charges? | https://groww.in/help/stocks/sx-pricing/what-are-intraday-charges |
| What are IPFT charges? | https://groww.in/help/stocks/sx-pricing/what-are-ipft-charges--35 |
| What are transaction charges by exchange? | https://groww.in/help/stocks/sx-pricing/what-are-transaction-charges-by-exchange |
| What does blocked amount mean in UPI? | https://groww.in/help/stocks/sx-ipo/what-does-blocked-amount-mean-in-upi |
| What is a client master report (CMR)? | https://groww.in/help/stocks/sx-reports/what-is-a-client-master-report--cmr---97 |
| What is a stocks capital gains report? | https://groww.in/help/stocks/sx-reports/what-is-a-capital-gain-or-tax-p-l-report--20 |
| What is a stocks P&L (Profit and Loss) report? | https://groww.in/help/stocks/sx-reports/what-is-a-p-l-report--28 |
| What is an F&O P&L (Profit and Loss) report? | https://groww.in/help/stocks/sx-reports/what-is-a-f-o-p-l-report--10 |
| What is IPO? | https://groww.in/help/stocks/sx-ipo/what-is-ipo |
| What is Pre-apply for an IPO? | https://groww.in/help/stocks/sx-ipo/what-is-pre-apply-for-an-ipo--38 |
| What is price range, lot size and cutoff price in an IPO? | https://groww.in/help/stocks/sx-ipo/what-is-lot-size-and-cutoff-price-in-an-ipo |
| What is SEBI turnover charge? | https://groww.in/help/stocks/sx-pricing/what-is-sebi-turnover-charge |
| What is stamp duty on Stocks and F&O purchases? | https://groww.in/help/stocks/sx-pricing/what-is-stamp-duty |
| What is STT? | https://groww.in/help/stocks/sx-pricing/what-is-stt |
| What is the charge for buy order (delivery)? | https://groww.in/help/stocks/sx-pricing/what-is-the-charge-for-buy-order-delivery |
| What is the HNI category in an IPO? | https://groww.in/help/stocks/sx-ipo/what-is-the-hni-category-in-an-ipo--97 |
| What is the maximum amount which I can invest in an IPO? | https://groww.in/help/stocks/sx-ipo/what-is-the-minimum-and-maximum-amount-which-i-can-invest-in-an-ipo |
| When can I withdraw the sell amount? | https://groww.in/help/stocks/order/when-can-i-withdraw-the-sell-amount-1 |
| When will I receive the application number for an IPO bid I pre-applied for? | https://groww.in/help/stocks/sx-ipo/when-will-i-receive-my-application-number-for-the-pre-applied-ipo--15 |
| When will I receive the mandate request for an IPO bid I pre-applied for? | https://groww.in/help/stocks/sx-ipo/i-pre-applied-for-the-ipo-but-did-not-receive-any-mandate-request--when-will-i-receive-the-mandate-request--44 |
| When will the amount get added to my balance after I modify or cancel my order? | https://groww.in/help/stocks/sx-pricing/when-will-the-amount-get-added-to-my-groww-balance-after-i-modify-or-cancel-my-order--58 |
| Where can I find my IPO allotment status? | https://groww.in/help/stocks/sx-ipo/what-is-my-allotment-status |
| Why did I not get IPO allotment? | https://groww.in/help/stocks/sx-ipo/why-did-i-not-get-an-allotment |
| Why is Groww balance negative? | https://groww.in/help/stocks/sx-pricing/why-is-groww-balance-negative--67 |

## 5. Education links (for refusals)

| Title | Used when | URL |
|---|---|---|
| AMFI: the role of an adviser or distributor in selecting a scheme | advice | https://www.mutualfundssahihai.com/en/what-is-the-role-of-an-investment-advisor-or-a-mutual-fund-distributor-in-selecting-a-scheme |
| AMFI: what is a mutual fund | basics | https://www.mutualfundssahihai.com/en/what-is-a-mutual-fund |
| SEBI: personal investments | how to invest | https://investor.sebi.gov.in/personalinvestments.html |
| SEBI SCORES: investor grievances | complaint | https://scores.sebi.gov.in/ |
| SEBI investor education | general | https://investor.sebi.gov.in/ |

## 6. Weekly loop and discovery

| URL | What it gives | Job |
|---|---|---|
| https://play.google.com/store/apps/details?id=com.nextbillion.groww | Groww's Play Store reviews (newest first, last 28 days; names and images are never stored, text is redacted) | `jobs.reviews`, weekly |
| https://groww.in/support-sitemap.xml | The list of Groww help pages | `jobs.help_pages`, weekly |
