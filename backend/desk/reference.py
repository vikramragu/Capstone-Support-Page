"""Fixed reference data: the 20 schemes, education links, excluded sources and the
help-page topics. Each value here was checked during phase 0 (5 to 6 Dec 2026).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Scheme:
    scheme_code: int  # AMFI code, Direct Plan Growth Option
    name: str  # name we show
    amfi_name: str  # exact name in AMFI's NAV and TER files
    category: str
    groww_url: str
    aliases: tuple[str, ...] = ()  # former or alternative official names


_G = "https://groww.in/mutual-funds/"

# architecture.md section 4. Aliases are names seen in SEBI's filings list or
# Groww's URLs for the same scheme (edge case FN-02).
SCHEMES: tuple[Scheme, ...] = (
    Scheme(119018, "HDFC Large Cap Fund", "HDFC Large Cap Fund", "Equity: Large Cap",
           _G + "hdfc-large-cap-fund-direct-growth", ("HDFC Top 100 Fund",)),
    Scheme(118989, "HDFC Mid Cap Fund", "HDFC Mid Cap Fund", "Equity: Mid Cap",
           _G + "hdfc-mid-cap-fund-direct-growth", ("HDFC Mid-Cap Opportunities Fund",)),
    Scheme(130503, "HDFC Small Cap Fund", "HDFC Small Cap Fund", "Equity: Small Cap",
           _G + "hdfc-small-cap-fund-direct-growth"),
    Scheme(118955, "HDFC Flexi Cap Fund", "HDFC Flexi Cap Fund", "Equity: Flexi Cap",
           _G + "hdfc-equity-fund-direct-growth", ("HDFC Equity Fund",)),
    Scheme(130498, "HDFC Large & Mid Cap Fund", "HDFC Large & Mid Cap Fund", "Equity: Large & Mid Cap",
           _G + "hdfc-large-mid-cap-fund-direct-growth", ("HDFC Large and Mid Cap Fund",)),
    Scheme(149368, "HDFC Multi Cap Fund", "HDFC Multi Cap Fund", "Equity: Multi Cap",
           _G + "hdfc-multi-cap-fund-direct-growth"),
    Scheme(118950, "HDFC Focused Fund", "HDFC Focused Fund", "Equity: Focused",
           _G + "hdfc-focused-fund-direct-growth", ("HDFC Focused 30 Fund",)),
    Scheme(118935, "HDFC Value Fund", "HDFC Value Fund", "Equity: Value",
           _G + "hdfc-value-fund-direct-plan-growth", ("HDFC Capital Builder Value Fund",)),
    Scheme(119060, "HDFC ELSS Tax Saver Fund", "HDFC ELSS - Tax Saver Fund", "Equity: ELSS (lock-in)",
           _G + "hdfc-elss-tax-saver-fund-direct-plan-growth", ("HDFC ELSS Tax saver",)),
    Scheme(119063, "HDFC Nifty 50 Index Fund", "HDFC Nifty 50 Index Fund", "Index fund",
           _G + "hdfc-nifty-50-index-fund-direct-growth"),
    Scheme(119065, "HDFC BSE Sensex Index Fund", "HDFC BSE Sensex Index Fund", "Index fund",
           _G + "hdfc-bse-sensex-index-fund-direct-growth"),
    Scheme(118968, "HDFC Balanced Advantage Fund", "HDFC Balanced Advantage Fund", "Hybrid: Balanced Advantage",
           _G + "hdfc-balanced-advantage-fund-direct-growth"),
    Scheme(119062, "HDFC Aggressive Hybrid Fund", "HDFC Aggressive Hybrid Fund", "Hybrid: Aggressive",
           _G + "hdfc-aggressive-hybrid-fund-direct-plan-growth", ("HDFC Hybrid Equity Fund",)),
    Scheme(119131, "HDFC Multi Asset Allocation Fund", "HDFC Multi Asset Allocation Fund", "Hybrid: Multi Asset",
           _G + "hdfc-multi-asset-allocation-fund-direct-growth", ("HDFC Multi-Asset Allocation Fund",)),
    Scheme(129052, "HDFC Arbitrage Fund", "HDFC Arbitrage Fund", "Hybrid: Arbitrage",
           _G + "hdfc-arbitrage-fund-direct-growth"),
    Scheme(119091, "HDFC Liquid Fund", "HDFC Liquid Fund", "Debt: Liquid",
           _G + "hdfc-liquid-fund-direct-growth"),
    Scheme(119110, "HDFC Overnight Fund", "HDFC Overnight Fund", "Debt: Overnight",
           _G + "hdfc-overnight-fund-direct-growth"),
    Scheme(119016, "HDFC Short Term Fund", "HDFC Short Term Fund", "Debt: Short Term",
           _G + "hdfc-short-term-fund-direct-plan-growth", ("HDFC Short Term Debt Fund",)),
    Scheme(128629, "HDFC Banking and PSU Debt Fund", "HDFC Banking and PSU Debt Fund", "Debt: Banking and PSU",
           _G + "hdfc-banking-and-psu-debt-fund-direct-growth"),
    Scheme(119066, "HDFC Children's Fund", "HDFC Children's Fund", "Solution Oriented: Children's (lock-in)",
           _G + "hdfc-children%27s-fund-direct-plan"),
)  # fmt: skip

SCHEME_BY_CODE = {s.scheme_code: s for s in SCHEMES}
SCHEME_BY_AMFI_NAME = {s.amfi_name: s for s in SCHEMES}


@dataclass(frozen=True)
class EduLink:
    url: str
    title: str
    used_when: str


# research.md section 2H (opened 5 Dec 2026).
EDU_LINKS: tuple[EduLink, ...] = (
    EduLink(
        "https://www.mutualfundssahihai.com/en/what-is-the-role-of-an-investment-advisor-or-a-mutual-fund-distributor-in-selecting-a-scheme",
        "AMFI: the role of an adviser or distributor in selecting a scheme",
        "advice",
    ),
    EduLink("https://www.mutualfundssahihai.com/en/what-is-a-mutual-fund", "AMFI: what is a mutual fund", "basics"),
    EduLink("https://investor.sebi.gov.in/personalinvestments.html", "SEBI: personal investments", "how_to_invest"),
    EduLink("https://scores.sebi.gov.in/", "SEBI SCORES: investor grievances", "complaint"),
    EduLink("https://investor.sebi.gov.in/", "SEBI investor education", "general"),
)

# Pages kept out of answers, with the reason (research.md section 2D).
_INSTANT_CREDIT_PAGE = (
    "https://groww.in/help/payments/payments/"
    "money-has-been-deducted-from-my-groww-balance-but-i-havent-received-it-in-my-bank-account-2"
)
_TWO_DAY_WITHDRAWAL_PAGE = (
    "https://groww.in/help/payments/payments/how-do-i-check-the-withdrawal-request-in-my-bank-account-1"
)
EXCLUDED_SOURCES: dict[str, str] = {
    _TWO_DAY_WITHDRAWAL_PAGE: (
        "Says 'up to 2 working days', which conflicts with Groww's main withdrawal page and the tracking page "
        "('up to 1 working day'). Decided 6 Dec 2026: keep 'up to 1 working day'; this page is not cited."
    ),
    _INSTANT_CREDIT_PAGE: (
        "Instant-credit withdrawal page conflicts with 'up to 1 working day'; lower priority, not cited."
    ),
}

# Help pages (research.md 2D): a needs-based set chosen from the review themes
# (charges, withdrawals, SIP and autopay, KYC, IPO how-to, login and OTP,
# statements and tax). Whole categories first, then keyword matches.
HELP_CATEGORIES: frozenset[str] = frozenset({
    "mutual-funds/mf-sip", "mutual-funds/sip", "mutual-funds/mf-autopay", "mutual-funds/mf-dashboard",
    "mutual-funds/mf-others", "mutual-funds/switch-to-direct",
    "my-account/ma-kyc", "my-account/ma-account-details", "my-account/ma-bank-accounts",
    "my-account/ma-others", "my-account/account-frozen",
    "payments/payments-charges", "payments/groww-balance", "payments/deposit",
    "stocks/sx-ipo", "stocks/sx-pricing", "stocks/sx-reports",
})  # fmt: skip
HELP_KEYWORD_CATEGORIES: frozenset[str] = frozenset({
    "mutual-funds/order", "mutual-funds/searchable", "mutual-funds/discoverable",
    "my-account/searchable", "my-account/discoverable", "my-account/payments",
    "payments/payments", "payments/discoverable", "payments/order",
    "stocks/order", "stocks/searchable", "stocks/discoverable",
})  # fmt: skip
# In priority order: when there are more matches than places, earlier topics win.
HELP_KEYWORDS: tuple[str, ...] = (
    "withdraw", "redeem", "redemption", "statement", "capital-gain", "tax", "otp", "login", "password",
    "mobile-number", "nominee", "kyc", "mandate", "autopay", "brokerage", "charge", "cancel", "refund",
    "sip", "ipo",
)  # fmt: skip
MAX_HELP_PAGES = 180

PRICING_PAGES: dict[str, str] = {
    "stocks": "https://groww.in/pricing",
    "futures_and_options": "https://groww.in/pricing/futures-and-options",
    "mutual_funds": "https://groww.in/pricing/mutual-funds",
}

# Suggested questions for an empty chat (architecture.md 3). Each was run through the full
# pipeline on 8 Dec 2026 and got a cited answer. Seeded once; staff edit them afterwards.
STARTER_QUESTIONS: tuple[tuple[str, str], ...] = (
    ("What is the exit load of HDFC Mid Cap Fund?", "fund_facts"),
    ("What is the expense ratio of HDFC Flexi Cap Fund?", "fund_facts"),
    ("How do I cancel my SIP?", "how_to"),
    ("How do I withdraw money from my Groww balance?", "how_to"),
    ("What is Groww's brokerage on stocks?", "charges"),
    ("Are there any charges for investing in mutual funds on Groww?", "charges"),
)
