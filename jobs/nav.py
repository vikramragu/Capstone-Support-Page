"""Daily NAV from AMFI's NAVAll.txt, for every plan and option of the 20 schemes.

All or nothing: if the file's columns change or any scheme's Direct Growth row is
missing, nothing is stored and the run is marked failed (edge cases DF-03, DF-04).

    uv run python -m jobs.nav
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from desk.db import get_engine
from desk.db.schema import nav_latest
from desk.guard.logging_filter import setup_logging
from desk.ingest.common import JobFailed, PoliteClient, job_run, now
from desk.ingest.parsers import parse_nav_file

NAV_URL = "https://portal.amfiindia.com/spages/NAVAll.txt"
CITE_URL = "https://www.amfiindia.com/net-asset-value/nav-download"


def run(engine: sa.Engine | None = None, http: PoliteClient | None = None) -> dict:
    engine = engine or get_engine()
    http = http or PoliteClient()
    with job_run(engine, "nav") as state:
        r = http.get(NAV_URL)
        if r.status_code != 200:
            raise JobFailed(f"AMFI NAV file returned HTTP {r.status_code}")
        rows = parse_nav_file(r.text)
        checked = now()
        changed = 0
        with engine.begin() as conn:
            existing = {
                row.amfi_code: (row.nav, row.nav_date)
                for row in conn.execute(sa.select(nav_latest.c.amfi_code, nav_latest.c.nav, nav_latest.c.nav_date))
            }
            for row in rows:
                if existing.get(row.amfi_code) != (row.nav, row.nav_date):
                    changed += 1
                values = dict(
                    scheme_code=row.scheme_code, plan=row.plan, option=row.option, isin_growth=row.isin_growth,
                    isin_reinvest=row.isin_reinvest, nav=row.nav, nav_date=row.nav_date, source_url=CITE_URL,
                    last_checked=checked,
                )  # fmt: skip
                conn.execute(
                    insert(nav_latest)
                    .values(amfi_code=row.amfi_code, **values)
                    .on_conflict_do_update(index_elements=[nav_latest.c.amfi_code], set_=values)
                )
        dates = sorted({r.nav_date for r in rows})
        state.summary.update(rows=len(rows), changed=changed, nav_dates=[d.isoformat() for d in dates])
    return state.summary


if __name__ == "__main__":
    setup_logging()
    run()
