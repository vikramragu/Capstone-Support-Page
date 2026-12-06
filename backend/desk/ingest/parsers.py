"""Parsers for each source. Pure functions: text in, rows out. Each one checks the
shape it expects and raises JobFailed instead of guessing (implementation-plan.md
phase 2: "if any check fails, the job stores nothing")."""

from __future__ import annotations

import io
import json
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from desk.ingest.common import JobFailed, html_to_text, next_data, to_decimal
from desk.reference import SCHEME_BY_AMFI_NAME

# --- AMFI NAV file -----------------------------------------------------------------

NAV_COLUMNS = [
    "Scheme Code", "ISIN Div Payout/ ISIN Growth", "ISIN Div Reinvestment",
    "Scheme Name", "Plan", "Option", "Net Asset Value", "Date",
]  # fmt: skip


@dataclass(frozen=True)
class NavRow:
    amfi_code: int
    scheme_code: int
    plan: str
    option: str
    isin_growth: str | None
    isin_reinvest: str | None
    nav: Decimal
    nav_date: date


def parse_nav_file(text: str) -> list[NavRow]:
    """All plans and options of our 20 schemes. Rows without a plan or option
    (closed plans) and rows without a valid NAV are skipped (edge case DF-05)."""
    lines = text.splitlines()
    header = next((line for line in lines if line.startswith("Scheme Code")), None)
    if header is None:
        raise JobFailed("NAV file has no header line")
    cols = [c.strip() for c in header.split(";")]
    if cols != NAV_COLUMNS:  # edge case DF-04: column change stops the job
        raise JobFailed(f"NAV file columns changed: {cols}")
    rows = []
    for line in lines:
        parts = [p.strip() for p in line.split(";")]
        if len(parts) != len(NAV_COLUMNS) or not parts[0].isdigit():
            continue
        scheme = SCHEME_BY_AMFI_NAME.get(parts[3])
        if scheme is None or not parts[4] or not parts[5]:
            continue
        nav = to_decimal(parts[6])
        if nav is None or nav <= 0:
            continue
        rows.append(
            NavRow(
                amfi_code=int(parts[0]),
                scheme_code=scheme.scheme_code,
                plan=parts[4],
                option=parts[5],
                isin_growth=None if parts[1] in ("", "-") else parts[1],
                isin_reinvest=None if parts[2] in ("", "-") else parts[2],
                nav=nav,
                nav_date=datetime.strptime(parts[7], "%d-%b-%Y").date(),
            )
        )
    missing = {s.scheme_code for s in SCHEME_BY_AMFI_NAME.values()} - {
        r.amfi_code for r in rows if r.amfi_code == r.scheme_code
    }
    if missing:
        raise JobFailed(f"NAV file is missing the Direct Growth row for schemes {sorted(missing)}")
    return rows


# --- AMFI TER export ---------------------------------------------------------------

TER_COLUMNS = [
    "NSDL Scheme Code", "Scheme Name", "Scheme Type", "Scheme Category", "TER Date",
    "Regular Plan - Base Expense Ratio (BER) (%)", "Regular Plan - Brokerage cost (%)",
    "Regular Plan - Transaction Cost incurred for the purpose of execution of trade (%)",
    "Regular Plan - Statutory Levies (including GST) (%)", "Regular Plan - Total TER (%)",
    "Direct Plan - Base Expense Ratio (BER) (%)", "Direct Plan - Brokerage cost (%)",
    "Direct Plan - Transaction Cost incurred for the purpose of execution of trade (%)",
    "Direct Plan - Statutory Levies (including GST) (%)", "Direct Plan - Total TER (%)",
]  # fmt: skip


@dataclass(frozen=True)
class TerRow:
    scheme_code: int
    ter_date: date
    plan: str  # direct or regular
    base: Decimal | None
    brokerage: Decimal | None
    transaction_cost: Decimal | None
    statutory_levies: Decimal | None
    total: Decimal


def parse_ter_excel(content: bytes) -> list[TerRow]:
    import openpyxl  # imported here so the API process doesn't need it

    ws = openpyxl.load_workbook(io.BytesIO(content), read_only=True).active
    rows_iter = ws.iter_rows(values_only=True)
    header = None
    for row in rows_iter:
        if row and row[0] == "NSDL Scheme Code":
            header = [str(c).strip() if c is not None else "" for c in row]
            break
    if header is None:
        raise JobFailed("TER file has no header row")
    if header[: len(TER_COLUMNS)] != TER_COLUMNS:
        raise JobFailed(f"TER file columns changed: {header}")

    out = []
    for row in rows_iter:
        if not row or len(row) < len(TER_COLUMNS) or not row[1]:
            continue
        scheme = SCHEME_BY_AMFI_NAME.get(str(row[1]).strip())
        if scheme is None:
            continue
        ter_date = row[4].date() if isinstance(row[4], datetime) else row[4]
        for plan, offset in (("regular", 5), ("direct", 10)):
            total = to_decimal(row[offset + 4])
            if total is None:
                continue
            out.append(
                TerRow(
                    scheme_code=scheme.scheme_code,
                    ter_date=ter_date,
                    plan=plan,
                    base=to_decimal(row[offset]),
                    brokerage=to_decimal(row[offset + 1]),
                    transaction_cost=to_decimal(row[offset + 2]),
                    statutory_levies=to_decimal(row[offset + 3]),
                    total=total,
                )
            )
    return out


# --- Groww scheme page -------------------------------------------------------------


@dataclass
class GrowwScheme:
    scheme_code: int
    facts: dict[str, tuple[str, Any, str | None]]  # fact_type -> (text, number, unit)
    missing: list[str]
    unofficial: list[str]
    nav: Decimal | None
    nav_date: date | None
    ter_total: Decimal | None
    ter_base: Decimal | None
    ter_date: date | None


def _lock_in_months(lock: dict | None) -> int:
    lock = lock or {}
    return int(lock.get("years") or 0) * 12 + int(lock.get("months") or 0) + round(int(lock.get("days") or 0) / 30)


def _clean(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def parse_groww_scheme(page_html: str, expected_code: int) -> GrowwScheme:
    """Only the listed fields are read. Returns, ratings, holdings and peer
    comparisons are never read (research.md 2K)."""
    data = next_data(page_html)
    d = data.get("props", {}).get("pageProps", {}).get("mfServerSideData")
    if not d:
        raise JobFailed("Groww page has no mfServerSideData")
    code = int(str(d.get("scheme_code") or 0))
    if code != expected_code:  # an old URL can redirect to a different scheme (DF-08a)
        raise JobFailed(f"Groww page is for scheme {code}, expected {expected_code}")

    facts: dict[str, tuple[str, Any, str | None]] = {}
    missing: list[str] = []
    unofficial: list[str] = []

    def put(fact_type: str, text: Any, num: Any = None, unit: str | None = None) -> None:
        t = _clean(text)
        if t:
            facts[fact_type] = (t, num, unit)
        else:
            missing.append(fact_type)

    put("exit_load", d.get("exit_load"))
    put("min_sip", f"₹{d.get('min_sip_investment')}" if d.get("min_sip_investment") else None,
        d.get("min_sip_investment"), "INR")  # fmt: skip
    put("min_lumpsum", f"₹{d.get('min_investment_amount')}" if d.get("min_investment_amount") else None,
        d.get("min_investment_amount"), "INR")  # fmt: skip
    months = _lock_in_months(d.get("lock_in"))
    put("lock_in_months", f"{months} months" if months else "No lock-in", months, "months")
    put("benchmark", d.get("benchmark_name"))
    put("fund_manager", d.get("fund_manager"))
    risk = ((d.get("return_stats") or [{}])[0] or {}).get("risk")  # current level, not nfo_risk
    put("risk_level", risk)
    put("objective", d.get("description"))
    if "groww" in facts.get("benchmark", ("",))[0].lower():
        unofficial.append("benchmark")  # e.g. "Groww Equity Hybrid" (DF-08b)

    fund_expense = (d.get("historic_fund_expense") or [{}])[0] or {}
    ter_date_raw = fund_expense.get("as_on_date")
    nav_date_raw = d.get("nav_date")
    return GrowwScheme(
        scheme_code=code,
        facts=facts,
        missing=missing,
        unofficial=unofficial,
        nav=to_decimal(d.get("nav")),
        nav_date=datetime.strptime(nav_date_raw, "%d-%b-%Y").date() if nav_date_raw else None,
        ter_total=to_decimal(fund_expense.get("expense_ratio", d.get("expense_ratio"))),
        ter_base=to_decimal(fund_expense.get("base_expense_ratio", d.get("base_expense_ratio"))),
        ter_date=datetime.fromisoformat(ter_date_raw).date() if ter_date_raw else None,
    )


# --- Groww help page ---------------------------------------------------------------

_ANSWER_HTML = re.compile(r'"answerHtml"\s*:\s*("(?:[^"\\]|\\.)*")')
_QUESTION_TITLE = re.compile(r'"questionTitle"\s*:\s*("(?:[^"\\]|\\.)*")')
_CATEGORY = re.compile(r'"categoryName"\s*:\s*("(?:[^"\\]|\\.)*")')
_TITLE_TAG = re.compile(r"<title[^>]*>(.*?)</title>", re.S)


class HelpPageEmpty(JobFailed):
    """The URL is still in the sitemap but serves Groww's generic shell with no
    answer: the question is no longer published. Treated as removed (DF-14)."""


@dataclass(frozen=True)
class HelpPage:
    title: str
    body_text: str
    category: str | None


def parse_help_page(page_html: str) -> HelpPage:
    m = _ANSWER_HTML.search(page_html)
    if not m:
        raise HelpPageEmpty("help page has no answer (no longer published)")
    body = html_to_text(json.loads(m.group(1)))
    if len(body.split()) < 5:
        raise HelpPageEmpty("help page answer is empty")
    t = _QUESTION_TITLE.search(page_html)
    title = json.loads(t.group(1)) if t else None
    if not title:
        tag = _TITLE_TAG.search(page_html)
        title = re.sub(r"\s*\|\s*Groww.*$", "", tag.group(1)).strip() if tag else ""
    c = _CATEGORY.search(page_html)
    # Strip the in-app button hint at the end ("Click the 'SIPs' button below ...").
    body = re.sub(r"\s*Click (?:on )?the [‘'\"][^’'\"]+[’'\"] button below[^.]*\.?\s*$", "", body).strip()
    return HelpPage(title=_clean(title), body_text=body, category=json.loads(c.group(1)) if c else None)


# --- Groww pricing pages -----------------------------------------------------------


@dataclass(frozen=True)
class Charge:
    name: str
    value: str
    condition: str | None


_PATH_LABELS = {
    "diffDayValues": "Delivery", "sameDayValues": "Intraday",
    "equity": "Equity", "commodity": "Commodity", "currency": "Currency",
    "future": "Futures", "option": "Options",
}  # fmt: skip


def _sides(d: dict) -> str:
    sides = [s for s in ("buy", "sell") if d.get(s)]
    return " and ".join(sides) if sides else ""


def _regulatory(title: str, node: Any, path: list[str], out: list[Charge]) -> None:
    if isinstance(node, dict) and "titleLine1" in node:
        value = _clean(f"{node.get('titleLine1', '')} {node.get('titleLine2', '')}")
        cond = ", ".join([_PATH_LABELS.get(p, p) for p in path] + ([f"on {_sides(node)}"] if _sides(node) else []))
        if value:
            out.append(Charge(title, value, cond or None))
        return
    if isinstance(node, dict):
        for k, v in node.items():
            if k != "title":
                _regulatory(title, v, [*path, k], out)


def parse_pricing_page(page_html: str) -> list[Charge]:
    props = next_data(page_html).get("props", {}).get("pageProps", {})
    out: list[Charge] = []
    if "mfPricingData" in props:
        p = (props["mfPricingData"] or {}).get("pricing") or {}
        for key in ("basic", "common"):
            item = p.get(key) or {}
            if item.get("title"):
                out.append(Charge(item["title"], f"{item.get('prefix', '')}{item.get('amount', '')}",
                                  _clean(" ".join(item.get("description") or [])) or None))  # fmt: skip
        prime = p.get("prime") or {}
        note = _clean(" ".join(prime.get("description") or [])) or None
        for c in prime.get("charges") or []:
            out.append(Charge(f"{prime.get('title', 'Commission')}: {c.get('category')}", c.get("amount", ""), note))
        if len(out) < 3:
            raise JobFailed("mutual fund pricing page has fewer charges than expected")
        return out

    cfg = props.get("stockPricingConfig") or props.get("fnoPricingConfig")
    if not cfg:
        raise JobFailed(f"pricing page has no known pricing data (keys: {list(props)})")
    for item in cfg.get("mainPricingList") or []:
        condition = _clean(f"{item.get('description1', '')} {item.get('description2', '')}") or None
        out.append(Charge(item["title"], f"{item.get('prefix', '')}{item.get('amount', '')}", condition))
    for item in cfg.get("otherCharges") or []:
        out.append(Charge(item["title"], _clean(item.get("description")), None))
    for item in cfg.get("penalities") or []:
        out.append(Charge(item["heading"], _clean(item.get("value")), _clean(item.get("subHeading")) or None))
    for item in cfg.get("regulatoryChargesList") or []:
        _regulatory(item.get("title", ""), item, [], out)
    if len(out) < 5:
        raise JobFailed("pricing page has fewer charges than expected")
    return out


def render_charges(segment_title: str, charges: list[Charge]) -> str:
    lines = [f"Groww charges: {segment_title}"]
    for c in charges:
        lines.append(f"- {c.name}: {c.value}" + (f" ({c.condition})" if c.condition else ""))
    return "\n".join(lines)
