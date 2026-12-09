"""Weekly job: fresh Play Store reviews, the indexer (so the week's questions are
grouped, RQG-05), then the weekly loop up to the approval gate.

    uv run python -m jobs.weekly                      # the last full week (Monday to Sunday, IST)
    uv run python -m jobs.weekly --week 2026-11-23    # a given week (its Monday)
    uv run python -m jobs.weekly --replace            # redo a week whose approvals haven't run
    uv run python -m jobs.weekly --skip-fetch         # don't fetch reviews or run the indexer first
"""

from __future__ import annotations

import argparse
import logging
from datetime import date

from desk.agents.harness import AgentContext
from desk.clients import EmbeddingClient, GroqClient
from desk.db import get_engine
from desk.guard.logging_filter import setup_logging
from desk.ingest.common import job_run
from desk.vector import read_only_client
from desk.weekly.run import last_full_week, run_week
from jobs import indexer, reviews

log = logging.getLogger("jobs.weekly")


def main(argv: list[str] | None = None) -> dict:
    p = argparse.ArgumentParser()
    p.add_argument("--week", type=date.fromisoformat, default=None, help="Monday of the week (IST)")
    p.add_argument("--replace", action="store_true")
    p.add_argument("--skip-fetch", action="store_true")
    args = p.parse_args(argv)
    setup_logging()
    week = args.week or last_full_week()
    if week.weekday() != 0:
        raise SystemExit(f"--week must be a Monday; {week} is not")
    fetch_failed = False
    if not args.skip_fetch:
        try:  # WL-05: a failed fetch keeps the stored reviews; the pulse says so
            reviews.run()
        except Exception as exc:  # noqa: BLE001 - recorded in job_runs by reviews.run
            fetch_failed = True
            log.warning("weekly: review fetch failed (%s); using reviews stored so far", type(exc).__name__)
        indexer.run()
    engine = get_engine()
    from desk.clients import GeminiClient

    ctx = AgentContext(
        engine=engine,
        groq=GroqClient(),
        gemini=GeminiClient(),
        embedder=EmbeddingClient(),
        qdrant=read_only_client(),  # the weekly loop only searches; writes go through the indexer
        progress=lambda step: log.info("weekly: %s", step),
    )  # fmt: skip
    with job_run(engine, "weekly") as state:
        result = run_week(ctx, week, replace=args.replace, fetch_failed=fetch_failed)
        state.summary.update(week=week.isoformat(), pulse_id=result.pulse_id, explainer_id=result.explainer_id,
                             approvals=result.approval_ids, tokens=ctx.tokens, **result.summary)  # fmt: skip
    return state.summary


if __name__ == "__main__":
    main()
