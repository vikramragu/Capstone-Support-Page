"""Run every ingestion job in order (first load, or a full refresh).

uv run python -m jobs.run_all
"""

from __future__ import annotations

import logging

from desk.guard.logging_filter import setup_logging
from jobs import groww_facts, help_pages, indexer, nav, pricing, reviews, seed, ter

log = logging.getLogger("jobs.run_all")

ORDER = [
    ("seed", seed.run),
    ("nav", nav.run),
    ("ter", ter.run),
    ("groww_facts", groww_facts.run),  # after nav and ter: it checks Groww against AMFI
    ("pricing", pricing.run),
    ("help_pages", help_pages.run),
    ("reviews", reviews.run),
    ("indexer", indexer.run),
]


def main() -> dict:
    setup_logging()
    results = {}
    for name, fn in ORDER:
        try:
            results[name] = fn()
        except Exception as exc:  # noqa: BLE001  (recorded in job_runs; carry on with the next job)
            results[name] = f"FAILED: {type(exc).__name__}"
    for name, result in results.items():
        log.info("%s: %s", name, result)
    return results


if __name__ == "__main__":
    main()
