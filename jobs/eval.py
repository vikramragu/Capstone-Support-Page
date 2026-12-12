"""Evaluation runs (architecture.md 11.3; implementation-plan.md phase 6).

    uv run python -m jobs.eval --suite full        # every set, about 100 questions (~130k Groq tokens)
    uv run python -m jobs.eval --suite smoke       # about 15 questions, for the daily scheduled run
    uv run python -m jobs.eval --suite reviewer    # planted bad replies and good replies (Gemini only)
    uv run python -m jobs.eval --suite pulse       # the latest pulse: caps, quotes, traces (no model)
    uv run python -m jobs.eval --suite retrieval   # chunk overlap and score threshold (embeddings only)
    uv run python -m jobs.eval --suite full --sets howto,charges --limit 5   # part of a suite

Questions are tagged as evaluation traffic (RQ-08). Results go to eval_runs and eval_results.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys

from desk.agents.harness import AgentContext
from desk.agents.pipeline import Desk
from desk.clients import EmbeddingClient, GeminiClient, GroqClient
from desk.config import get_settings
from desk.db import get_engine
from desk.evals import checks, report
from desk.evals.cases import SETS, load_cases
from desk.evals.retrieval import tune
from desk.evals.runner import run_cases
from desk.guard.chat_guard import ChatGuard
from desk.guard.logging_filter import setup_logging
from desk.vector import read_only_client

log = logging.getLogger("jobs.eval")


def _desk(engine):
    # Evaluation traffic gets its own, higher rate limit; visitors keep the normal one.
    s = get_settings().model_copy(update={"chat_per_minute": 1000, "chat_per_day": 100000})
    return Desk(
        engine=engine,
        groq=GroqClient(),
        gemini=GeminiClient(),
        embedder=EmbeddingClient(),
        qdrant=read_only_client(),
        settings=s,
        guard=ChatGuard(s),
    )


def run_questions(
    engine, suite: str, sets: tuple[str, ...], limit: int | None, notes: str | None, only: set[str] | None = None
) -> dict:
    with engine.connect() as conn:
        cases = load_cases(conn, sets, smoke=suite == "smoke")
    if only:
        cases = [c for c in cases if c.id in only]
    if limit:
        cases = cases[:limit]
    run_id = report.start_run(engine, suite, notes)
    log.info("eval run %s: %s cases", run_id, len(cases))
    done = []

    def progress(r):
        done.append(r)
        log.info("[%s/%s] %s %s", len(done), len(cases), "PASS" if r.passed else "FAIL", r.case.id)

    results = run_cases(_desk(engine), cases, on_result=progress)
    report.save_cases(engine, run_id, results)

    pulse = checks.latest_pulse_checks(engine)
    feas = checks.feasibility(results, pulse)
    eval_replies = [r.reply_id for r in results if r.reply_id and r.metrics.get("reply_type") in ("fact", "how_to")]
    edits = checks.edits_check(engine, eval_replies)
    ground = checks.grounding(engine, results, pulse)
    agents = checks.agent_metrics(engine, results, None, pulse)
    by_set: dict[str, dict] = {}
    for r in results:
        b = by_set.setdefault(r.case.set, {"cases": 0, "passed": 0})
        b["cases"] += 1
        b["passed"] += r.passed
    totals = {
        "cases": {
            "total": len(results),
            "passed": sum(r.passed for r in results),
            "pass_rate": round(sum(r.passed for r in results) / len(results), 3) if results else None,
            "by_set": by_set,
        },
        "brief_checks": {"feasibility": feas, "edits": edits, "grounding": ground},
        "agents": agents,
    }
    report.finish_run(engine, run_id, totals)
    return {"run_id": run_id, **totals}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--suite", choices=report.SUITES, default="smoke")
    ap.add_argument("--sets", default=None, help=f"comma-separated subset of {','.join(SETS)}")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--cases", default=None, help="comma-separated case ids, e.g. how-07,how-20")
    ap.add_argument("--notes", default=None)
    args = ap.parse_args(argv)
    setup_logging()
    engine = get_engine()

    if args.suite in ("full", "smoke"):
        sets = tuple(args.sets.split(",")) if args.sets else SETS
        only = set(args.cases.split(",")) if args.cases else None
        out = run_questions(
            engine, args.suite, sets, args.limit, args.notes or ("cases: " + args.cases if only else None), only
        )
        bc = out["brief_checks"]
        print(json.dumps({"run": out["run_id"], "cases": out["cases"], "agents": out["agents"]}, indent=2, default=str))
        for name in ("feasibility", "edits", "grounding"):
            print(f"{'PASS' if bc[name]['passed'] else 'FAIL'}  brief check: {name}")
        return 0 if all(bc[n]["passed"] for n in bc) else 1

    run_id = report.start_run(engine, args.suite, args.notes)
    if args.suite == "reviewer":
        ctx = AgentContext(engine=engine, is_eval=True, gemini=GeminiClient())
        rv = checks.reviewer_planted(ctx)
        report.save_extra(engine, run_id, "reviewer", [{**x, "passed": x["caught"]} for x in rv["planted"]])
        report.save_extra(engine, run_id, "reviewer", [{**x, "passed": x["caught"] is False} for x in rv["good"]])
        report.finish_run(engine, run_id, {"reviewer": rv})
        print(json.dumps({k: v for k, v in rv.items() if k not in ("planted", "good")}, indent=2))
        return 0
    if args.suite == "pulse":
        pc = checks.latest_pulse_checks(engine)
        report.finish_run(engine, run_id, {"pulse": pc})
        print(json.dumps(pc, indent=2))
        return 0 if pc.get("pulse_within_cap") and pc.get("all_themes_traced") and pc.get("quotes_verbatim") else 1
    # retrieval
    with engine.connect() as conn:
        cases = load_cases(conn, ("howto", "charges"))
    t = tune(engine, cases)
    report.finish_run(engine, run_id, t)
    summary = {
        k: {kk: vv for kk, vv in v.items() if kk not in ("cases", "threshold_sweep")} for k, v in t["configs"].items()
    }
    print(json.dumps({**{k: v for k, v in t.items() if k != "configs"}, "configs": summary}, indent=2))
    print(json.dumps(t["configs"][str(t["best_overlap_tokens"])]["threshold_sweep"], indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
