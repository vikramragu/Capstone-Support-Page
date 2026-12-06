"""Expense ratios from AMFI's TER data (the export behind amfiindia.com/ter-of-mf-schemes).

Downloads this month and last month for HDFC Mutual Fund (MF_ID=9), keeps every
daily row for our 20 schemes in ``ter_daily`` (so Groww's value can be checked
against AMFI for the same date), and sets the current expense ratio facts from
the latest date: total (quoted by default) and base.

All or nothing: changed columns or a missing scheme store nothing (DF-08c).

    uv run python -m jobs.ter
"""

from __future__ import annotations

from datetime import date

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from desk.db import get_engine
from desk.db.schema import ter_daily
from desk.guard.logging_filter import setup_logging
from desk.ingest.common import JobFailed, PoliteClient, job_run, now, upsert_fact
from desk.ingest.parsers import TerRow, parse_ter_excel
from desk.reference import SCHEMES

API = "https://www.amfiindia.com/api"
CITE_URL = "https://www.amfiindia.com/ter-of-mf-schemes"
HDFC_MF_ID = 9


def _financial_year(d: date) -> str:
    start = d.year if d.month >= 4 else d.year - 1
    return f"{start}-{start + 1}"


def _months(http: PoliteClient, today: date) -> list[str]:
    """MonthNumber values (e.g. '12-2026'), newest first, across this and last financial year."""
    months: list[str] = []
    for fy in (_financial_year(today), _financial_year(date(today.year - 1, today.month, 1))):
        r = http.get(f"{API}/populate-ter-month", params={"year": fy})
        if r.status_code != 200:
            raise JobFailed(f"AMFI TER months returned HTTP {r.status_code}")
        months += [m["MonthNumber"] for m in r.json()]
    if not months:
        raise JobFailed("AMFI TER has no months listed")
    return months


def run(engine: sa.Engine | None = None, http: PoliteClient | None = None, today: date | None = None) -> dict:
    engine = engine or get_engine()
    http = http or PoliteClient()
    today = today or date.today()
    with job_run(engine, "ter") as state:
        rows: list[TerRow] = []
        used = []
        for month in _months(http, today)[:2]:  # this month and last month
            r = http.get(
                f"{API}/populate-te-rdata-revised",
                params={"MF_ID": HDFC_MF_ID, "Month": month, "strCat": -1, "strType": -1, "excel": "true"},
            )
            if r.status_code != 200:
                raise JobFailed(f"AMFI TER export for {month} returned HTTP {r.status_code}")
            month_rows = parse_ter_excel(r.content)
            if month_rows:
                rows += month_rows
                used.append(month)

        direct = [r for r in rows if r.plan == "direct"]
        missing = {s.scheme_code for s in SCHEMES} - {r.scheme_code for r in direct}
        if missing:
            raise JobFailed(f"AMFI TER data is missing schemes {sorted(missing)}")

        fetched = now()
        facts = {"inserted": 0, "updated": 0, "unchanged": 0}
        with engine.begin() as conn:
            for r in rows:
                values = dict(
                    base=r.base, brokerage=r.brokerage, transaction_cost=r.transaction_cost,
                    statutory_levies=r.statutory_levies, total=r.total, source_url=CITE_URL, fetched_at=fetched,
                )  # fmt: skip
                conn.execute(
                    insert(ter_daily)
                    .values(scheme_code=r.scheme_code, ter_date=r.ter_date, plan=r.plan, **values)
                    .on_conflict_do_update(index_elements=["scheme_code", "ter_date", "plan"], set_=values)
                )
            for s in SCHEMES:
                latest = max((r for r in direct if r.scheme_code == s.scheme_code), key=lambda r: r.ter_date)
                for fact_type, value in (("expense_ratio_total", latest.total), ("expense_ratio_base", latest.base)):
                    if value is None:
                        continue
                    result = upsert_fact(
                        conn, scheme_code=s.scheme_code, fact_type=fact_type, value_text=f"{value}%",
                        value_num=value, unit="%", as_of=latest.ter_date, source="amfi", source_url=CITE_URL,
                    )  # fmt: skip
                    facts[result] += 1
        state.summary.update(months=used, daily_rows=len(rows), facts=facts)
    return state.summary


if __name__ == "__main__":
    setup_logging()
    run()
