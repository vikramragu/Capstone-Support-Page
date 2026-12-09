"""The weekly loop (problem-statement.md 4.1; implementation-plan.md phase 4).

reviews of the week → keep reviews with a topic → embed → small clusters → name
clusters → merge into at most 5 themes → top 3 with quotes → repeated questions →
pulse → explainer → pending approvals. Stops at the approval gate.

Everything for the week is stored in one transaction at the end, so a failed run
stores nothing (AP: no half-written pulse).
"""

from __future__ import annotations

import logging
import time as _time
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

import sqlalchemy as sa

from desk.agents.harness import AgentContext, Budget
from desk.db.schema import (
    approvals,
    explainers,
    pulses,
    question_groups,
    review_cluster_members,
    review_clusters,
    reviews,
    themes,
)
from desk.guard.pii import redact_text
from desk.intake import IST
from desk.weekly.approvals import create_approvals
from desk.weekly.clustering import has_topic, make_clusters, merge_themes, name_clusters
from desk.weekly.explainer import build_explainer
from desk.weekly.pulse import Pulse, RepeatedQuestion, quote_candidates, write_pulse

log = logging.getLogger("desk.weekly")


class WeekExists(RuntimeError):
    pass


def last_full_week(today: date | None = None) -> date:
    today = today or datetime.now(IST).date()
    return today - timedelta(days=today.weekday() + 7)


def week_bounds(week_start: date) -> tuple[datetime, datetime]:
    start = datetime.combine(week_start, time.min, tzinfo=IST)
    return start.astimezone(UTC), (start + timedelta(days=7)).astimezone(UTC)


@dataclass
class WeeklyResult:
    week_start: date
    pulse_id: int | None = None
    explainer_id: int | None = None
    approval_ids: list[int] = field(default_factory=list)
    summary: dict[str, Any] = field(default_factory=dict)


def _clear_week(conn: sa.Connection, week_start: date) -> None:
    """--replace: remove a week's draft results, unless an approval already ran."""
    pulse_id = conn.execute(sa.select(pulses.c.id).where(pulses.c.week_start == week_start)).scalar()
    if pulse_id is not None:
        done = conn.execute(
            sa.select(sa.func.count())
            .select_from(approvals)
            .where(approvals.c.pulse_id == pulse_id, approvals.c.status.in_(["approved", "executed"]))
        ).scalar_one()
        if done:
            raise WeekExists("an approval for this week already ran; its pulse can't be replaced")
        conn.execute(sa.delete(approvals).where(approvals.c.pulse_id == pulse_id))
        conn.execute(sa.delete(pulses).where(pulses.c.id == pulse_id))
    conn.execute(sa.delete(explainers).where(explainers.c.week_start == week_start, explainers.c.status != "approved"))
    cluster_ids = [
        r.id for r in conn.execute(sa.select(review_clusters.c.id).where(review_clusters.c.week_start == week_start))
    ]
    if cluster_ids:
        conn.execute(sa.delete(review_cluster_members).where(review_cluster_members.c.cluster_id.in_(cluster_ids)))
        conn.execute(sa.delete(review_clusters).where(review_clusters.c.id.in_(cluster_ids)))
    conn.execute(sa.delete(themes).where(themes.c.week_start == week_start))


def run_week(
    ctx: AgentContext, week_start: date, *, replace: bool = False, sleep=None, fetch_failed: bool = False
) -> WeeklyResult:
    s = ctx.settings
    out = WeeklyResult(week_start=week_start)
    ctx.budget = Budget(seconds=3600, max_rounds=10, max_tool_calls=50)
    with ctx.engine.connect() as conn:
        if conn.execute(sa.select(pulses.c.id).where(pulses.c.week_start == week_start)).scalar() and not replace:
            raise WeekExists(f"a pulse for the week of {week_start} already exists (use --replace)")
        start, end = week_bounds(week_start)
        rows = conn.execute(
            sa.select(reviews.c.review_id, reviews.c.content_redacted)
            .where(reviews.c.review_at >= start, reviews.c.review_at < end)
            .order_by(reviews.c.review_at)
        ).all()
        repeated = [
            RepeatedQuestion(r.canonical_text, r.count)
            for r in conn.execute(
                sa.select(question_groups.c.canonical_text, question_groups.c.count)
                .where(question_groups.c.week_start == week_start, question_groups.c.count >= s.repeat_threshold)
                .order_by(question_groups.c.count.desc())
            )
        ]
    kept = [(r.review_id, r.content_redacted) for r in rows if has_topic(r.content_redacted, s.weekly_min_words)]
    out.summary.update(reviews=len(rows), with_topic=len(kept), repeated_questions=len(repeated))
    if len(kept) < 20:
        raise RuntimeError(f"only {len(kept)} reviews with a topic in the week of {week_start}; too few for themes")

    ctx.progress("Embedding reviews")
    vectors = ctx.embedder.embed([redact_text(t) for _, t in kept])
    clusters = make_clusters(kept, vectors, s.weekly_clusters_max, s.weekly_samples_per_cluster)
    pause = sleep or _time.sleep  # gaps keep each minute under 120b's token limit (architecture.md 10.2)
    calls = name_clusters(ctx, clusters, gap_seconds=s.weekly_call_gap_seconds, sleep=pause)
    pause(s.weekly_call_gap_seconds)
    all_themes = merge_themes(ctx, clusters)
    if not all_themes:
        raise RuntimeError("no review cluster had a clear topic")
    top = all_themes[:3]
    used: set[str] = set()
    candidates = []
    for t in top:  # different reviews for each theme
        options = quote_candidates(t, used)
        used.update(rid for rid, _ in options)
        candidates.append(options)
    quotes = [opts[0] for opts in candidates if opts]
    pulse = Pulse(week_start=week_start, total_reviews=len(rows), themes=top, quotes=quotes, repeated=repeated)
    pause(s.weekly_call_gap_seconds)
    pulse = write_pulse(ctx, pulse, s.pulse_max_words, candidates)
    out.summary.update(
        clusters=len(clusters), naming_calls=calls, themes=len(all_themes), pulse_words=pulse.word_count()
    )

    # Explainer: the top themes' confusions in order, until one is supported by our sources (at most 3 tries).
    # Candidates: theme-level confusions first, then cluster-level ones from the top themes (largest first).
    cluster_confusions = [
        c.confusion for t in top for c in sorted(t.clusters, key=lambda c: -len(c.review_ids)) if c.confusion
    ]
    confusions = list(dict.fromkeys([t.confusion for t in top + all_themes if t.confusion] + cluster_confusions))[:3]
    explainer, confusion, tried = None, "", []
    for question in confusions:
        pause(s.weekly_call_gap_seconds)
        tried.append(question)
        explainer = build_explainer(ctx, question, s.explainer_max_bullets)
        if explainer:
            confusion = question
            break
    out.summary.update(confusions_tried=tried)
    out.summary.update(confusion=confusion or None, explainer=bool(explainer))

    # Store everything for the week in one transaction.
    with ctx.engine.begin() as conn:
        if replace:
            _clear_week(conn, week_start)
        theme_ids = {}
        for rank, t in enumerate(all_themes, 1):
            theme_ids[id(t)] = conn.execute(
                sa.insert(themes)
                .values(
                    week_start=week_start, name=t.name, summary=t.summary, review_count=len(t.review_ids), rank=rank
                )
                .returning(themes.c.id)
            ).scalar_one()
        theme_of = {c.index: theme_ids[id(t)] for t in all_themes for c in t.clusters}
        for c in clusters:
            cid = conn.execute(
                sa.insert(review_clusters)
                .values(week_start=week_start, label=c.label or None, theme_id=theme_of.get(c.index))
                .returning(review_clusters.c.id)
            ).scalar_one()
            conn.execute(sa.insert(review_cluster_members), [{"cluster_id": cid, "review_id": r} for r in c.review_ids])
        body = pulse.markdown()
        pulse_id = conn.execute(
            sa.insert(pulses)
            .values(
                week_start=week_start,
                body_md=body,
                word_count=pulse.word_count(),
                status="pending_approval",
                details=pulse.details(
                    with_topic=out.summary.get("with_topic"),
                    themes_total=len(all_themes),
                    fetch_failed=fetch_failed,
                ),
            )
            .returning(pulses.c.id)
        ).scalar_one()
        explainer_id, preview = None, None
        doc_blocks = pulse.doc_blocks()
        email_body = body
        if explainer:
            explainer_id = conn.execute(
                sa.insert(explainers)
                .values(
                    week_start=week_start,
                    topic=explainer.title,
                    bullets=explainer.bullets,
                    links=explainer.links,
                    evidence_ids=[e.id for e in explainer.evidence],
                    status="pending_approval",
                )
                .returning(explainers.c.id)
            ).scalar_one()
            preview = {
                "question": explainer.question,
                "title": explainer.title,
                "bullets": explainer.bullets,
                "links": explainer.links,
                "flags": explainer.flags,
            }
            doc_blocks += explainer.doc_blocks()
            email_body += "\n\n" + explainer.markdown()
        out.approval_ids = create_approvals(
            conn,
            pulse_id=pulse_id,
            explainer_id=explainer_id,
            doc_target=s.pulse_doc_id,
            email_to=s.pulse_email_to,
            doc_blocks=doc_blocks,
            email_subject=f"Weekly product pulse: {pulse.week_label}",
            email_body=email_body,
            explainer_preview=preview,
        )
        out.pulse_id, out.explainer_id = pulse_id, explainer_id
    return out
