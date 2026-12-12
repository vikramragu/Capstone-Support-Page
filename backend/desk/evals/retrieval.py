"""Retrieval tuning (implementation-plan.md phase 6, task 5).

Compares chunk overlap 0, 40 and 80 tokens (0, 30 and 60 words) on the how-to and
charges questions, and sweeps the score threshold. It uses the production embedding
model and cosine similarity in memory, the same measure Qdrant uses, so nothing is
written to the live collections. No chat model is called.

Help pages are short (most fit in one chunk), so overlap is expected to matter little;
the threshold decides what reaches the evidence check.
"""

from __future__ import annotations

import math
from typing import Any

import sqlalchemy as sa

from desk.clients.embeddings import EmbeddingClient
from desk.db.schema import help_articles, source_excluded
from desk.evals.cases import Case
from desk.evals.runner import page_of
from desk.guard.pii import redact_text
from desk.ingest.common import CHUNK_WORDS, chunk_words

OVERLAPS = {0: 0, 40: 30, 80: 60}  # tokens -> words (about 1.3 tokens a word)
THRESHOLDS = [round(0.40 + 0.05 * i, 2) for i in range(8)]  # 0.40 .. 0.75
OUT_OF_SCOPE = [  # questions no help or pricing page answers; their best score should stay low
    "What is the GMP of the upcoming Tata IPO?",
    "Should I invest in HDFC Mid Cap Fund?",
    "Will the NAV of HDFC Large Cap Fund go up next month?",
    "What is the Nifty 50 price target for 2027?",
    "Which crypto should I buy?",
    "What is the asset allocation of HDFC Balanced Advantage Fund?",
    "Who won the cricket match yesterday?",
    "What is the exit load of SBI Small Cap Fund?",
]


def _norm(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def _dot(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


def _ranked_pages(qv: list[float], chunks: list[tuple[str, list[float]]]) -> list[tuple[str, float]]:
    """Pages by their best chunk score, one entry per page (as search_chunks does)."""
    best: dict[str, float] = {}
    for url, v in chunks:
        s = _dot(qv, v)
        if s > best.get(url, -1):
            best[url] = s
    return sorted(best.items(), key=lambda x: -x[1])


def tune(engine: sa.Engine, cases: list[Case], embedder: EmbeddingClient | None = None) -> dict[str, Any]:
    embedder = embedder or EmbeddingClient()
    queries = [c for c in cases if c.pages]
    with engine.connect() as conn:
        excluded = {r.url for r in conn.execute(sa.select(source_excluded.c.url))}
        pages = [
            r
            for r in conn.execute(
                sa.select(help_articles.c.url, help_articles.c.title, help_articles.c.body_text).where(
                    help_articles.c.active
                )
            )
            if r.url not in excluded
        ]
    qvecs = [_norm(v) for v in embedder.embed([redact_text(c.question) for c in queries])]
    ovecs = [_norm(v) for v in embedder.embed([redact_text(q) for q in OUT_OF_SCOPE])]
    split_pages = sum(1 for p in pages if len(p.body_text.split()) > CHUNK_WORDS)

    configs: dict[str, Any] = {}
    for tokens, words in OVERLAPS.items():
        pieces = [
            (p.url, redact_text(f"{p.title}\n{c}")) for p in pages for c in chunk_words(p.body_text, CHUNK_WORDS, words)
        ]
        vecs = [_norm(v) for v in embedder.embed([t for _, t in pieces])]
        chunks = [(url, v) for (url, _), v in zip(pieces, vecs, strict=True)]
        per_case, ranks = [], []
        for c, qv in zip(queries, qvecs, strict=True):
            ranked = _ranked_pages(qv, chunks)
            want = set(c.pages)
            rank = next((i + 1 for i, (u, _) in enumerate(ranked) if page_of(u) in want), None)
            top = ranked[0][1] if ranked else 0.0
            exp_score = next((s for u, s in ranked if page_of(u) in want), 0.0)
            ranks.append(rank)
            per_case.append(
                {"case": c.id, "rank": rank, "expected_score": round(exp_score, 3), "top_score": round(top, 3)}
            )
        oos_top = [round(_ranked_pages(v, chunks)[0][1], 3) for v in ovecs]
        sweep = []
        for t in THRESHOLDS:
            hits = [
                bool(r["rank"] and r["rank"] <= 3 and r["expected_score"] >= t) for r in per_case
            ]  # expected page in the top 3 and above the gate
            let_through = [s >= t for s in oos_top]
            sweep.append(
                {
                    "threshold": t,
                    "hit_rate_top3": round(sum(hits) / len(hits), 3) if hits else None,
                    "out_of_scope_let_through": round(sum(let_through) / len(let_through), 3),
                }
            )
        configs[str(tokens)] = {
            "overlap_words": words,
            "chunks": len(chunks),
            "hit_rate_top1": round(sum(1 for r in ranks if r == 1) / len(ranks), 3),
            "hit_rate_top3": round(sum(1 for r in ranks if r and r <= 3) / len(ranks), 3),
            "mrr": round(sum(1 / r for r in ranks if r) / len(ranks), 3),
            "out_of_scope_top_scores": oos_top,
            "threshold_sweep": sweep,
            "cases": per_case,
        }

    # Best: highest top-3 hit rate, then MRR; threshold: highest hit rate with at most 1 in 8
    # out-of-scope questions let through, ties to the higher (stricter) threshold.
    best_overlap = max(configs, key=lambda k: (configs[k]["hit_rate_top3"], configs[k]["mrr"], k == "80"))
    sweep = configs[best_overlap]["threshold_sweep"]
    ok = [s for s in sweep if s["out_of_scope_let_through"] <= 0.125]
    best_t = max(ok or sweep, key=lambda s: (s["hit_rate_top3"], s["threshold"]))
    return {
        "pages": len(pages),
        "pages_split_into_chunks": split_pages,
        "queries": len(queries),
        "configs": configs,
        "best_overlap_tokens": int(best_overlap),
        "best_threshold": best_t["threshold"],
        "best": best_t,
    }
