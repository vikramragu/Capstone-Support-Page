"""Tools the Agentic RAG can call (architecture.md 7.3). Each returns evidence
items, never free text, and each call counts against the question's budget."""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime

import sqlalchemy as sa
from qdrant_client import models

from desk.agents.harness import AgentContext, Evidence, record_run
from desk.clients.vectors import search
from desk.db.schema import (
    edu_links,
    explainers,
    fund_facts,
    help_articles,
    help_chunks,
    nav_latest,
    platform_charges,
    ter_daily,
    trusted_answers,
)
from desk.guard.pii import Redacted
from desk.reference import Scheme

AMFI_NAV_URL = "https://www.amfiindia.com/net-asset-value/nav-download"
AMFI_TER_URL = "https://www.amfiindia.com/ter-of-mf-schemes"


def _d(value) -> date | None:
    """Timestamps become dates for the "last updated" footer."""
    return value.date() if isinstance(value, datetime) else value


def get_fund_fact(ctx: AgentContext, scheme: Scheme, fact_type: str, plan: str = "direct") -> Evidence | None:
    """Current, live fact only: flagged or stale facts are not served (DF-07, DF-08)."""
    ctx.budget.tool("get_fund_fact")
    if fact_type.startswith("expense_ratio") and plan == "regular":
        return _regular_ter(ctx, scheme, base=fact_type == "expense_ratio_base")
    with ctx.engine.connect() as conn:
        row = conn.execute(
            sa.select(fund_facts).where(
                fund_facts.c.scheme_code == scheme.scheme_code,
                fund_facts.c.fact_type == fact_type,
                fund_facts.c.is_current,
                fund_facts.c.status == "live",
            )
        ).first()
    record_run(
        ctx,
        agent="rag",
        step="get_fund_fact",
        tools=[{"tool": "get_fund_fact", "scheme": scheme.scheme_code, "fact": fact_type}],
        evidence_ids=[f"fact:{row.id}"] if row else [],
    )
    if not row:
        return None
    tier = "amfi" if row.source == "amfi" else "groww_scheme"
    title = "AMFI: expense ratios of mutual fund schemes" if row.source == "amfi" else f"Groww: {scheme.name}"
    return Evidence(
        id=f"fact:{row.id}",
        text=f"{scheme.name} | {fact_type} | {row.value_text}",
        source_url=row.source_url,
        title=title,
        source_tier=tier,
        as_of=row.as_of,
        last_checked=_d(row.last_checked),
    )


def _regular_ter(ctx: AgentContext, scheme: Scheme, base: bool) -> Evidence | None:
    with ctx.engine.connect() as conn:
        row = conn.execute(
            sa.select(ter_daily)
            .where(ter_daily.c.scheme_code == scheme.scheme_code, ter_daily.c.plan == "regular")
            .order_by(ter_daily.c.ter_date.desc())
            .limit(1)
        ).first()
    if not row:
        return None
    value = row.base if base else row.total
    return Evidence(
        id=f"ter:{scheme.scheme_code}:regular:{row.ter_date}",
        text=f"{scheme.name} | regular plan {'base' if base else 'total'} expense ratio | {value}%",
        source_url=AMFI_TER_URL,
        title="AMFI: expense ratios of mutual fund schemes",
        source_tier="amfi",
        as_of=row.ter_date,
    )


def get_nav(ctx: AgentContext, scheme: Scheme, plan: str = "direct", option: str = "growth") -> Evidence | None:
    ctx.budget.tool("get_nav")
    plan_name = "Regular Plan" if plan == "regular" else "Direct Plan"
    with ctx.engine.connect() as conn:
        rows = conn.execute(
            sa.select(nav_latest).where(
                nav_latest.c.scheme_code == scheme.scheme_code,
                nav_latest.c.plan == plan_name,
                nav_latest.c.status == "live",
            )
        ).all()
    want = "growth" if option == "growth" else "idcw"
    row = next((r for r in rows if want in r.option.lower()), None)
    record_run(
        ctx,
        agent="rag",
        step="get_nav",
        tools=[{"tool": "get_nav", "scheme": scheme.scheme_code, "plan": plan, "option": option}],
        evidence_ids=[f"nav:{row.amfi_code}"] if row else [],
    )
    if not row:
        return None
    return Evidence(
        id=f"nav:{row.amfi_code}:{row.nav_date}",
        text=f"{scheme.name} | {row.plan}, {row.option} | NAV {row.nav} | {row.nav_date:%d %b %Y}",
        source_url=row.source_url or AMFI_NAV_URL,
        title="AMFI: daily NAV",
        source_tier="amfi",
        as_of=row.nav_date,
    )


_CHARGE_WORDS = re.compile(r"[a-z]{3,}")


def get_platform_charge(ctx: AgentContext, query: str, limit: int = 4) -> list[Evidence]:
    """Groww's own charges whose name shares words with the question."""
    ctx.budget.tool("get_platform_charge")
    words = {
        w
        for w in _CHARGE_WORDS.findall(query.lower())
        if w not in {"what", "the", "for", "groww", "charge", "charges", "how", "much", "are", "does", "and"}
    }
    with ctx.engine.connect() as conn:
        rows = conn.execute(sa.select(platform_charges).where(platform_charges.c.is_current)).all()
    scored = []
    for r in rows:
        name_words = set(_CHARGE_WORDS.findall(f"{r.charge_name} {r.condition or ''} {r.segment}".lower()))
        overlap = len(words & name_words)
        if overlap:
            scored.append((overlap, r))
    scored.sort(key=lambda x: -x[0])
    out = [
        Evidence(
            id=f"charge:{r.id}",
            text=f"Groww charge ({r.segment.replace('_', ' ')}): {r.charge_name}: {r.value_text}"
            + (f" ({r.condition})" if r.condition else ""),
            source_url=r.source_url,
            title=f"Groww pricing: {r.segment.replace('_', ' ').title()}",
            source_tier="groww_pricing",
            last_checked=_d(r.last_checked),
            score=float(overlap),
        )
        for overlap, r in scored[:limit]
    ]
    record_run(
        ctx,
        agent="rag",
        step="get_platform_charge",
        tools=[{"tool": "get_platform_charge"}],
        evidence_ids=[e.id for e in out],
    )
    return out


def _embed(ctx: AgentContext, query: Redacted) -> list[float]:
    return ctx.embedder.embed([query])[0]


def search_chunks(
    ctx: AgentContext, query: Redacted, kinds: tuple[str, ...] = ("help", "pricing"), limit: int = 5
) -> list[Evidence]:
    """Help and pricing chunks above the score gate; one item per page; excluded pages never appear."""
    ctx.budget.tool("search_chunks")
    vector = _embed(ctx, query)
    hits = search(
        ctx.qdrant,
        "help_articles",
        vector,
        limit=limit * 2,
        query_filter=models.Filter(must=[models.FieldCondition(key="kind", match=models.MatchAny(any=list(kinds)))]),
    )
    threshold = ctx.settings.help_score_threshold
    out: list[Evidence] = []
    seen: set[str] = set()
    ids = [uuid.UUID(str(h.id)) for h in hits]
    with ctx.engine.connect() as conn:
        rows = {
            r.chunk_id: r
            for r in conn.execute(
                sa.select(
                    help_chunks.c.chunk_id,
                    help_chunks.c.text,
                    help_articles.c.url,
                    help_articles.c.title,
                    help_articles.c.kind,
                    help_articles.c.last_checked,
                    help_articles.c.active,
                )
                .join(help_articles, help_articles.c.id == help_chunks.c.article_id)
                .where(help_chunks.c.chunk_id.in_(ids))
            )
        }
    scores = []
    for h in hits:
        row = rows.get(uuid.UUID(str(h.id)))
        scores.append(round(h.score, 3))
        if row is None or not row.active or h.score < threshold or row.url in seen:
            continue
        seen.add(row.url)
        out.append(
            Evidence(
                id=f"chunk:{row.chunk_id}",
                text=row.text,
                source_url=row.url,
                title=row.title,
                source_tier=f"groww_{row.kind}",
                last_checked=_d(row.last_checked),
                score=round(h.score, 3),
            )
        )
        if len(out) >= limit:
            break
    record_run(
        ctx,
        agent="rag",
        step="search_chunks",
        input_text=query,
        tools=[{"tool": "search_chunks", "kinds": list(kinds)}],
        evidence_ids=[e.id for e in out],
        gate_results={"score_gate": threshold, "scores": scores, "titles": [e.title for e in out]},
    )
    return out


def evidence_still_valid(ctx: AgentContext, evidence_ids: list[str]) -> bool:
    """RG-04: a trusted answer is reused only while every source it used is unchanged."""
    with ctx.engine.connect() as conn:
        for eid in evidence_ids:
            kind, _, rest = eid.partition(":")
            if kind == "fact":
                ok = conn.execute(
                    sa.select(fund_facts.c.id).where(
                        fund_facts.c.id == int(rest), fund_facts.c.is_current, fund_facts.c.status == "live"
                    )
                ).first()
            elif kind == "chunk":
                ok = conn.execute(
                    sa.select(help_chunks.c.chunk_id).where(help_chunks.c.chunk_id == uuid.UUID(rest))
                ).first()
            elif kind == "charge":
                ok = conn.execute(
                    sa.select(platform_charges.c.id).where(
                        platform_charges.c.id == int(rest), platform_charges.c.is_current
                    )
                ).first()
            else:  # NAV and anything else changes too often to reuse
                ok = None
            if not ok:
                return False
    return True


def search_canonical(ctx: AgentContext, query: Redacted, scheme_code: int | None) -> list[Evidence]:
    """Approved explainers and staff-approved replies, searched first (architecture.md 7.4)."""
    ctx.budget.tool("search_canonical")
    vector = _embed(ctx, query)
    threshold = ctx.settings.canonical_score_threshold
    out: list[Evidence] = []
    scheme_filter = None
    if scheme_code is not None:  # RG-03: never reuse an answer about a different fund
        scheme_filter = models.Filter(
            must=[models.FieldCondition(key="scheme_code", match=models.MatchValue(value=scheme_code))]
        )
    ta_hits = search(
        ctx.qdrant, "trusted_answers", vector, limit=3, query_filter=scheme_filter, score_threshold=threshold
    )
    ex_hits = search(ctx.qdrant, "explainers", vector, limit=2, score_threshold=ctx.settings.explainer_score_threshold)
    with ctx.engine.connect() as conn:
        for h in ta_hits:
            row = conn.execute(
                sa.select(trusted_answers).where(
                    trusted_answers.c.id == int(h.id), trusted_answers.c.status == "active"
                )
            ).first()
            if row is None:
                continue
            if scheme_code is None and row.scheme_code is not None:
                continue
            if not evidence_still_valid(ctx, list(row.evidence_ids or [])):
                conn.execute(sa.update(trusted_answers).where(trusted_answers.c.id == row.id).values(status="stale"))
                conn.commit()
                continue
            out.append(
                Evidence(
                    id=f"trusted:{row.id}",
                    text=row.answer_text,
                    source_url=row.citation_url or "",
                    title="Staff-approved answer",
                    source_tier="trusted_answer",
                    last_checked=_d(row.approved_at),
                    score=round(h.score, 3),
                )
            )
        for h in ex_hits:
            row = conn.execute(
                sa.select(explainers).where(explainers.c.id == int(h.id), explainers.c.status == "approved")
            ).first()
            if row is None:
                continue
            out.append(
                Evidence(
                    id=f"explainer:{row.id}",
                    text="\n".join(str(b) for b in row.bullets),
                    source_url=(row.links or [""])[0],
                    title=f"Approved explainer: {row.topic}",
                    source_tier="explainer",
                    last_checked=_d(row.approved_at),
                    score=round(h.score, 3),
                )
            )
    record_run(
        ctx,
        agent="rag",
        step="search_canonical",
        input_text=query,
        tools=[{"tool": "search_canonical", "scheme": scheme_code}],
        evidence_ids=[e.id for e in out],
        gate_results={"threshold": threshold},
    )
    return out


def education_link(ctx: AgentContext, used_when: str) -> Evidence:
    with ctx.engine.connect() as conn:
        row = conn.execute(sa.select(edu_links).where(edu_links.c.used_when == used_when)).first()
    return Evidence(id=f"edu:{row.id}", text=row.title, source_url=row.url, title=row.title, source_tier="education")
