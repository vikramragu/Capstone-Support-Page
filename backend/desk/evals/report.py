"""Stores evaluation runs and builds the report the staff Evaluation page shows."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import sqlalchemy as sa

from desk.db.schema import eval_results, eval_runs
from desk.evals.checks import live_metrics
from desk.evals.runner import CaseResult

SUITES = ("full", "smoke", "reviewer", "pulse", "retrieval")


def start_run(engine: sa.Engine, suite: str, notes: str | None = None) -> int:
    with engine.begin() as conn:
        return conn.execute(sa.insert(eval_runs).values(kind=suite, notes=notes).returning(eval_runs.c.id)).scalar_one()


def save_cases(engine: sa.Engine, run_id: int, results: list[CaseResult]) -> None:
    if not results:
        return
    with engine.begin() as conn:
        conn.execute(
            sa.insert(eval_results),
            [
                {
                    "run_id": run_id,
                    "case_id": r.case.id,
                    "edge_case_id": r.case.edge,
                    "agent": r.case.set,
                    "passed": r.passed,
                    "metrics": r.metrics,
                    "details": {**r.details, "question_id": r.question_id, "reply_id": r.reply_id},
                }
                for r in results
            ],
        )


def save_extra(engine: sa.Engine, run_id: int, agent: str, rows: list[dict[str, Any]]) -> None:
    """Results that are not chat questions, e.g. the reviewer's planted replies."""
    if not rows:
        return
    with engine.begin() as conn:
        conn.execute(
            sa.insert(eval_results),
            [
                {
                    "run_id": run_id,
                    "case_id": r["case"],
                    "agent": agent,
                    "passed": bool(r.get("passed")),
                    "metrics": {k: v for k, v in r.items() if k not in ("case",)},
                }
                for r in rows
            ],
        )


def finish_run(engine: sa.Engine, run_id: int, totals: dict[str, Any]) -> None:
    with engine.begin() as conn:
        conn.execute(
            sa.update(eval_runs).where(eval_runs.c.id == run_id).values(finished_at=datetime.now(UTC), totals=totals)
        )


def _run_out(r) -> dict[str, Any]:
    return {
        "id": r.id,
        "suite": r.kind,
        "started_at": r.started_at.isoformat(),
        "finished_at": r.finished_at.isoformat() if r.finished_at else None,
        "totals": r.totals,
        "notes": r.notes,
    }


TREND_METRICS = {  # agent -> metrics to chart over runs
    "orchestrator": ["routing_accuracy"],
    "rag": ["hit_rate_top3_first_search", "not_covered_correct"],
    "response": ["groundedness", "citation_validity", "length_compliance"],
    "reviewer": ["catch_rate", "false_flag_rate"],
}


def build_report(engine: sa.Engine, trend_runs: int = 10) -> dict[str, Any]:
    with engine.connect() as conn:
        latest = {}
        for suite in SUITES:
            r = conn.execute(
                sa.select(eval_runs)
                .where(eval_runs.c.kind == suite, eval_runs.c.finished_at.is_not(None))
                .order_by(eval_runs.c.id.desc())
                .limit(1)
            ).first()
            if r:
                latest[suite] = _run_out(r)
        history = conn.execute(
            sa.select(eval_runs)
            .where(eval_runs.c.kind.in_(["full", "smoke"]), eval_runs.c.finished_at.is_not(None))
            .order_by(eval_runs.c.id.desc())
            .limit(trend_runs)
        ).all()
        main = latest.get("full") or latest.get("smoke")
        failures = []
        if main:
            failures = [
                {
                    "case": x.case_id,
                    "set": x.agent,
                    "edge": x.edge_case_id,
                    "question": (x.details or {}).get("question"),
                    "reply": (x.details or {}).get("reply"),
                    "reply_type": (x.metrics or {}).get("reply_type"),
                    "intent": (x.metrics or {}).get("intent"),
                }
                for x in conn.execute(
                    sa.select(eval_results)
                    .where(eval_results.c.run_id == main["id"], ~eval_results.c.passed)
                    .order_by(eval_results.c.id)
                )
            ]
    trend = []
    for r in reversed(history):
        agents = (r.totals or {}).get("agents", {})
        point = {"run": r.id, "suite": r.kind, "date": r.started_at.date().isoformat()}
        for agent, keys in TREND_METRICS.items():
            for k in keys:
                point[f"{agent}.{k}"] = (agents.get(agent) or {}).get(k)
        point["pass_rate"] = (r.totals or {}).get("cases", {}).get("pass_rate")
        trend.append(point)
    # The reviewer and retrieval suites may be newer than the main run; show their latest numbers.
    agents = dict((main or {}).get("totals", {}).get("agents", {}))
    if "reviewer" in latest and latest["reviewer"]["totals"].get("reviewer"):
        newer = not main or latest["reviewer"]["id"] > main["id"]
        if newer or not agents.get("reviewer"):
            agents["reviewer"] = latest["reviewer"]["totals"]["reviewer"]
    return {
        "latest": latest,
        "main_run": main,
        "agents": agents,
        "brief_checks": (main or {}).get("totals", {}).get("brief_checks"),
        "retrieval": (latest.get("retrieval") or {}).get("totals"),
        "failures": failures,
        "trend": trend,
        "live": live_metrics(engine),
    }
