"""Phase 4 exit check (implementation-plan.md), with real data and models.

1. The pulse stays within 250 words and the explainer within 6 bullets (two official links).
2. Every theme links back to its clusters and their review ids.
3. Nothing reaches Google Docs or Gmail before approval; approving one action doesn't approve another.
4. The link between loops:
   a. after the explainer is approved (and indexed), a matching chat question is answered from it;
   b. a question asked 5 times (5 sessions) appears in the next pulse.

    uv run python -m jobs.check_phase4 --week 2026-11-23          # checks 1 to 4a on an existing week
    uv run python -m jobs.check_phase4 --week 2026-11-23 --repeat  # also 4b: runs the following week (about 5 minutes)

Test data from 4b (5 questions, their group and that week's pulse) is removed afterwards.
"""

from __future__ import annotations

import argparse
import logging
import sys
import uuid
from datetime import date, timedelta

import sqlalchemy as sa
from qdrant_client import models

from desk.agents.harness import AgentContext
from desk.agents.pipeline import Desk
from desk.clients import EmbeddingClient, GeminiClient, GroqClient
from desk.config import get_settings
from desk.db import get_engine
from desk.db.schema import (
    agent_runs,
    approvals,
    explainers,
    pulses,
    question_groups,
    questions,
    replies,
    review_cluster_members,
    review_clusters,
    reviews,
    themes,
)
from desk.guard.chat_guard import ChatGuard
from desk.intake import accept_question
from desk.vector import admin_client, read_only_client
from desk.weekly.approvals import decide
from desk.weekly.pulse import word_count
from desk.weekly.run import run_week
from jobs import indexer


class NoMcp:
    """Fails loudly if anything tries to reach Google Docs or Gmail during the check."""

    def __getattr__(self, name):
        raise AssertionError(f"MCP was called ({name}) during the check")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--week", type=date.fromisoformat, required=True)
    ap.add_argument("--repeat", action="store_true")
    args = ap.parse_args(argv)
    logging.disable(logging.INFO)
    engine, s = get_engine(), get_settings()
    results: list[tuple[str, bool, str]] = []

    with engine.connect() as c:
        p = c.execute(sa.select(pulses).where(pulses.c.week_start == args.week)).one()
        ex = c.execute(sa.select(explainers).where(explainers.c.week_start == args.week)).first()
        ts = c.execute(sa.select(themes).where(themes.c.week_start == args.week)).all()
        aps = c.execute(sa.select(approvals).where(approvals.c.pulse_id == p.id)).all()
        trace_ok, trace_detail = True, []
        for t in ts:
            cl = c.execute(sa.select(review_clusters.c.id).where(review_clusters.c.theme_id == t.id)).all()
            n = c.execute(
                sa.select(sa.func.count()).select_from(review_cluster_members)
                .join(reviews, reviews.c.review_id == review_cluster_members.c.review_id)
                .where(review_cluster_members.c.cluster_id.in_([x.id for x in cl]))
            ).scalar_one()  # fmt: skip
            trace_ok &= bool(cl) and n == t.review_count
            trace_detail.append(f"{t.name}: {len(cl)} clusters, {n}/{t.review_count} reviews")

    # 1. caps
    results.append(
        ("1. Pulse within 250 words", word_count(p.body_md) <= s.pulse_max_words, f"{word_count(p.body_md)} words")
    )
    if ex:
        ok = len(ex.bullets) <= s.explainer_max_bullets and len(set(ex.links)) == 2
        results.append(
            ("1. Explainer within 6 bullets, two official links", ok, f"{len(ex.bullets)} bullets, links {ex.links}")
        )
    else:
        results.append(("1. Explainer exists for the week", False, "no explainer was built"))
    # 2. traceability
    results.append(("2. Every theme traces to clusters and review ids", trace_ok and bool(ts), "; ".join(trace_detail)))
    # 3. gate
    pending = {a.action_type: a.status for a in aps}
    results.append(
        (
            "3. Nothing written before approval (all approvals pending)",
            all(v == "pending" for v in pending.values()),
            str(pending),
        )
    )

    # 4a. approve only the explainer; the doc and email approvals must stay pending
    if ex:
        ex_ap = next(a for a in aps if a.action_type == "explainer_publish")
        decide(engine, ex_ap.id, True, mcp_factory=NoMcp)
        with engine.connect() as c:
            after = {
                a.action_type: a.status for a in c.execute(sa.select(approvals).where(approvals.c.pulse_id == p.id))
            }
        results.append(
            (
                "3. Approving the explainer approves nothing else",
                after["docs_append"] == "pending" and after["gmail_draft"] == "pending",
                str(after),
            )
        )
        indexer.run()
        question = next(a.payload["question"] for a in aps if a.action_type == "explainer_publish")
        settings = s.model_copy(update={"chat_per_minute": 1000, "chat_per_day": 100000})
        desk = Desk(engine=engine, groq=GroqClient(), gemini=GeminiClient(), embedder=EmbeddingClient(),
                    qdrant=read_only_client(), settings=settings, guard=ChatGuard(settings))  # fmt: skip
        a = desk.answer(question, session_id=f"eval-{uuid.uuid4().hex}", visitor="eval", is_eval=True)
        with engine.connect() as c:
            note = c.execute(
                sa.select(replies.c.routing_note).where(replies.c.id == uuid.UUID(a.reply_id))
            ).scalar_one()
        used = [x["id"] for x in note.get("sources_considered", []) if str(x["id"]).startswith("explainer:")]
        results.append(("4a. Chat answers the confusion from the approved explainer", bool(used),
                        f"[{a.reply_type}] {a.text} | routing note sources: {[x['id'] for x in note.get('sources_considered', [])]}"))  # fmt: skip

    # 4b. a question asked 5 times reaches the next pulse
    if args.repeat:
        nxt = args.week + timedelta(days=7)
        tag = uuid.uuid4().hex[:6]
        text = "Can I change the date of my SIP instalment?"
        ids = [
            accept_question(text, session_id=f"check4-{tag}-{i}", engine=engine).id for i in range(s.repeat_threshold)
        ]
        try:
            with engine.begin() as c:  # put them in the following week (IST), as if asked then
                c.execute(
                    sa.update(questions)
                    .where(questions.c.id.in_(ids))
                    .values(created_at=sa.text(f"'{nxt} 12:00+05:30'::timestamptz"))
                )
            indexer.run()
            ctx = AgentContext(
                engine=engine,
                groq=GroqClient(),
                gemini=GeminiClient(),
                embedder=EmbeddingClient(),
                qdrant=read_only_client(),
            )
            res = run_week(ctx, nxt, replace=True)
            with engine.connect() as c:
                body = c.execute(sa.select(pulses.c.body_md).where(pulses.c.id == res.pulse_id)).scalar_one()
            results.append(("4b. A question asked 5 times appears in the next pulse", text in body,
                            body[body.find("Asked repeatedly"):][:200] if "Asked repeatedly" in body else body[:200]))  # fmt: skip
        finally:  # remove the test data, including that week's pulse
            with engine.begin() as c:
                gids = [
                    r.group_id
                    for r in c.execute(sa.select(questions.c.group_id).where(questions.c.id.in_(ids)))
                    if r.group_id
                ]
                c.execute(sa.update(questions).where(questions.c.id.in_(ids)).values(group_id=None))
                if gids:
                    c.execute(sa.delete(question_groups).where(question_groups.c.id.in_(gids)))
                c.execute(sa.delete(agent_runs).where(agent_runs.c.question_id.in_(ids)))
                c.execute(sa.delete(questions).where(questions.c.id.in_(ids)))
                pid = c.execute(sa.select(pulses.c.id).where(pulses.c.week_start == nxt)).scalar()
                if pid:
                    c.execute(sa.delete(approvals).where(approvals.c.pulse_id == pid))
                    c.execute(sa.delete(pulses).where(pulses.c.id == pid))
                c.execute(sa.delete(explainers).where(explainers.c.week_start == nxt))
                cids = [
                    r.id for r in c.execute(sa.select(review_clusters.c.id).where(review_clusters.c.week_start == nxt))
                ]
                if cids:
                    c.execute(sa.delete(review_cluster_members).where(review_cluster_members.c.cluster_id.in_(cids)))
                    c.execute(sa.delete(review_clusters).where(review_clusters.c.id.in_(cids)))
                c.execute(sa.delete(themes).where(themes.c.week_start == nxt))
            admin_client().delete("questions", points_selector=models.PointIdsList(points=[str(i) for i in ids]))

    for name, ok, detail in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name}\n      {detail}")
    passed = sum(ok for _, ok, _ in results)
    print(f"\n{passed}/{len(results)} passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
