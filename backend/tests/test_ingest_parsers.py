"""Parsers and helpers for phase 2 ingestion, on small inputs shaped like the real sources."""

import json

import pytest

from desk.ingest.common import JobFailed, chunk_words, html_to_text
from desk.ingest.parsers import (
    NAV_COLUMNS,
    HelpPageEmpty,
    parse_groww_scheme,
    parse_help_page,
    parse_nav_file,
    parse_pricing_page,
)
from desk.reference import SCHEMES
from jobs.help_pages import choose_pages

# --- NAV ---------------------------------------------------------------------------


def nav_file(skip_code: int | None = None, header: list[str] = NAV_COLUMNS) -> str:
    lines = [";".join(header), " ", "Open Ended Schemes(Equity Scheme - Mid Cap Fund)", " ", "HDFC Mutual Fund", " "]
    for s in SCHEMES:
        if s.scheme_code != skip_code:
            lines.append(f"{s.scheme_code};INF0000;-;{s.amfi_name};Direct Plan;Growth Option;100.5;04-Dec-2026")
    lines.append("105758;INF0001;-;HDFC Mid Cap Fund;Regular Plan;Growth Option;208.57;04-Dec-2026")
    lines.append("100878;;;HDFC Liquid Fund;;;10;14-Apr-2015")  # closed plan: no plan/option
    lines.append("999999;INF9;-;Some Other Fund;Direct Plan;Growth Option;10;04-Dec-2026")
    return "\n".join(lines)


def test_nav_keeps_all_plans_of_our_schemes_only():
    rows = parse_nav_file(nav_file())
    codes = {r.amfi_code for r in rows}
    assert 105758 in codes and 100878 not in codes and 999999 not in codes
    assert len(rows) == len(SCHEMES) + 1
    mid = next(r for r in rows if r.amfi_code == 105758)
    assert mid.scheme_code == 118989 and mid.plan == "Regular Plan" and str(mid.nav) == "208.57"


def test_nav_column_change_stops_the_job():
    with pytest.raises(JobFailed, match="columns changed"):
        parse_nav_file(nav_file(header=NAV_COLUMNS[:-1]))


def test_nav_missing_scheme_stops_the_job():
    with pytest.raises(JobFailed, match="missing"):
        parse_nav_file(nav_file(skip_code=119066))


# --- Groww scheme page -------------------------------------------------------------


def groww_page(code: int = 118989, **overrides) -> str:
    data = {
        "scheme_code": str(code),
        "exit_load": "Exit load of 1% if redeemed within 1 year.\r\n",
        "min_sip_investment": 100,
        "min_investment_amount": 100,
        "lock_in": {"years": None, "months": None, "days": None},
        "benchmark_name": "NIFTY Midcap 150 Total Return Index",
        "fund_manager": "A Manager",
        "nfo_risk": "Moderately High",  # launch-time risk: must be ignored
        "return_stats": [{"risk": "Very High", "return1y": 3.2}],
        "description": "The scheme seeks long-term capital appreciation.",
        "nav": 231.595,
        "nav_date": "04-Dec-2026",
        "expense_ratio": "0.73",
        "base_expense_ratio": "0.59",
        "historic_fund_expense": [
            {"expense_ratio": 0.73, "base_expense_ratio": 0.59, "as_on_date": "2026-12-01T00:00:00"}
        ],
        "stats": [{"stat_1y": 3.27}],
        "holdings": [{"company_name": "X"}],
        "peerComparison": [{"search_id": "other"}],
    }
    data.update(overrides)
    nd = {"props": {"pageProps": {"mfServerSideData": data}}}
    return f'<html><script id="__NEXT_DATA__" type="application/json">{json.dumps(nd)}</script></html>'


def test_groww_reads_only_listed_facts():
    g = parse_groww_scheme(groww_page(), 118989)
    assert set(g.facts) == {
        "exit_load", "min_sip", "min_lumpsum", "lock_in_months", "benchmark", "fund_manager", "risk_level", "objective",
    }  # fmt: skip
    assert g.facts["exit_load"][0] == "Exit load of 1% if redeemed within 1 year."
    assert g.facts["risk_level"][0] == "Very High"  # current risk, not nfo_risk
    assert g.facts["lock_in_months"][:2] == ("No lock-in", 0)
    assert str(g.ter_total) == "0.73" and g.ter_date.isoformat() == "2026-12-01"
    assert not g.missing and not g.unofficial


def test_groww_page_for_another_scheme_is_rejected():
    with pytest.raises(JobFailed, match="expected 118987"):
        parse_groww_scheme(groww_page(code=128051), 118987)  # Corporate Bond URL -> Credit Risk


def test_groww_unofficial_benchmark_and_missing_fields():
    g = parse_groww_scheme(groww_page(benchmark_name="Groww Equity Hybrid", fund_manager=""), 118989)
    assert g.unofficial == ["benchmark"]
    assert "fund_manager" in g.missing


def test_groww_lock_in_in_months():
    g = parse_groww_scheme(groww_page(lock_in={"years": 3, "months": None, "days": None}), 118989)
    assert g.facts["lock_in_months"][:2] == ("36 months", 36)


# --- Help page ---------------------------------------------------------------------


def test_help_page_answer_and_title():
    answer = (
        "<div>To cancel your SIP:<ol><li>Open 'Mutual Funds'.</li><li>Tap 'Cancel SIP'.</li></ol>"
        "Note: SIPs due in 7 days can't be cancelled. "
        "Click the 'SIPs' button below to go directly to the SIP section.</div>"
    )
    page = (
        "<html><title>How can I cancel an ongoing SIP? | Groww</title><script>"
        + json.dumps({"questionTitle": "How can I cancel an ongoing SIP?", "categoryName": "MOSTASKEDFAQ",
                      "answerHtml": answer})[1:-1]
        + "</script></html>"
    )  # fmt: skip
    p = parse_help_page(page)
    assert p.title == "How can I cancel an ongoing SIP?"
    assert p.category == "MOSTASKEDFAQ"
    assert "1. Open 'Mutual Funds'." in p.body_text and "2. Tap 'Cancel SIP'." in p.body_text
    assert "button below" not in p.body_text  # in-app hint removed


def test_help_page_without_answer_counts_as_removed():
    with pytest.raises(HelpPageEmpty):
        parse_help_page("<html><title>x</title></html>")


# --- Pricing -----------------------------------------------------------------------


def test_stock_pricing_rows():
    cfg = {
        "mainPricingList": [
            {"title": "Account Opening", "amount": "0", "prefix": "₹", "description1": "trading & demat opening"},
            {"title": "Equity Brokerage", "amount": "20", "prefix": "₹", "description1": "per executed order"},
        ],
        "otherCharges": [{"title": "Pledge", "description": "₹20 per ISIN"}],
        "penalities": [{"heading": "Auto Square-off charges", "value": "₹50 per position", "subHeading": "intraday"}],
        "regulatoryChargesList": [
            {"title": "Stamp Duty", "diffDayValues": {"buy": True, "sell": False, "titleLine1": "0.015%"},
             "sameDayValues": {"buy": True, "sell": False, "titleLine1": "0.003%"}},
        ],
    }  # fmt: skip
    page = f'<script id="__NEXT_DATA__">{json.dumps({"props": {"pageProps": {"stockPricingConfig": cfg}}})}</script>'
    rows = parse_pricing_page(page)
    names = [(r.name, r.value, r.condition) for r in rows]
    assert ("Equity Brokerage", "₹20", "per executed order") in names
    assert ("Stamp Duty", "0.015%", "Delivery, on buy") in names
    assert ("Stamp Duty", "0.003%", "Intraday, on buy") in names


def test_unknown_pricing_page_fails():
    page = f'<script id="__NEXT_DATA__">{json.dumps({"props": {"pageProps": {"other": {}}}})}</script>'
    with pytest.raises(JobFailed):
        parse_pricing_page(page)


# --- Helpers -----------------------------------------------------------------------


def test_chunking_overlap():
    words = [f"w{i}" for i in range(450)]
    chunks = chunk_words(" ".join(words), size=200, overlap=60)
    assert [len(c.split()) for c in chunks] == [200, 200, 170]
    assert chunks[1].split()[0] == "w140"  # 60-word overlap with the first chunk
    assert chunk_words("short text") == ["short text"]


def test_html_to_text_lists():
    assert html_to_text("<div>Steps:<ol><li>One</li><li>Two</li></ol>Done</div>") == "Steps:\n1. One\n2. Two\nDone"


def test_keyword_pages_are_ranked_by_topic():
    import jobs.help_pages as hp

    sitemap = "".join(
        f"<loc>https://groww.in/help/payments/payments/{slug}</loc>"
        for slug in ["my-sip-failed", "my-otp-missing", "how-do-i-withdraw-money"]
    )
    old = hp.MAX_HELP_PAGES
    hp.MAX_HELP_PAGES = 2
    try:
        chosen = hp.choose_pages(sitemap, excluded=set())
    finally:
        hp.MAX_HELP_PAGES = old
    assert chosen[0].endswith("how-do-i-withdraw-money")  # withdrawals first
    assert len(chosen) == 2


def test_help_page_choice():
    sitemap = "".join(
        f"<loc>https://groww.in/help/{p}</loc>"
        for p in [
            "mutual-funds/mf-sip/how-to-cancel-my-sip",  # whole category
            "payments/payments/how-do-i-withdraw-money",  # keyword
            "payments/payments/what-is-groww-balance",  # no keyword
            "stocks/sx-fno/what-is-an-option",  # not a chosen topic
            "payments/payments/excluded-page",
        ]
    )
    chosen = choose_pages(sitemap, excluded={"https://groww.in/help/payments/payments/excluded-page"})
    assert chosen == [
        "https://groww.in/help/mutual-funds/mf-sip/how-to-cancel-my-sip",
        "https://groww.in/help/payments/payments/how-do-i-withdraw-money",
    ]
