"""Load the reference data: the 20 schemes, excluded sources and the education
links (each link is opened to confirm it still loads). Safe to run again.

    uv run python -m jobs.seed
"""

from __future__ import annotations

import logging

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from desk.db import get_engine
from desk.db.schema import edu_links, schemes, source_excluded
from desk.guard.logging_filter import setup_logging
from desk.ingest.common import PoliteClient, job_run, now
from desk.reference import EDU_LINKS, EXCLUDED_SOURCES, SCHEMES

log = logging.getLogger("jobs.seed")


def run(engine: sa.Engine | None = None, http: PoliteClient | None = None) -> dict:
    engine = engine or get_engine()
    http = http or PoliteClient()
    with job_run(engine, "seed") as state:
        with engine.begin() as conn:
            for s in SCHEMES:
                values = dict(
                    name=s.name, amfi_name=s.amfi_name, category=s.category, aliases=list(s.aliases),
                    groww_url=s.groww_url, active=True,
                )  # fmt: skip
                conn.execute(
                    insert(schemes)
                    .values(scheme_code=s.scheme_code, **values)
                    .on_conflict_do_update(index_elements=[schemes.c.scheme_code], set_=values)
                )
            for url, reason in EXCLUDED_SOURCES.items():
                conn.execute(
                    insert(source_excluded)
                    .values(url=url, reason=reason)
                    .on_conflict_do_update(index_elements=[source_excluded.c.url], set_={"reason": reason})
                )

        ok = 0
        for link in EDU_LINKS:
            checked = None
            try:
                r = http.get(link.url)
                if r.status_code == 200:
                    checked, ok = now(), ok + 1
                else:
                    state.problem(f"Education link returned HTTP {r.status_code}: {link.url}")
            except Exception as exc:  # noqa: BLE001
                state.problem(f"Education link failed ({type(exc).__name__}): {link.url}")
            values = {"title": link.title, "used_when": link.used_when}
            if checked:
                values["last_checked"] = checked
            with engine.begin() as conn:
                conn.execute(
                    insert(edu_links)
                    .values(url=link.url, **values)
                    .on_conflict_do_update(index_elements=[edu_links.c.url], set_=values)
                )
        state.summary.update(schemes=len(SCHEMES), excluded=len(EXCLUDED_SOURCES), edu_links_ok=ok)
    return state.summary


if __name__ == "__main__":
    setup_logging()
    run()
