"""Shared pieces for the ingestion jobs: a polite HTTP client, job run records,
HTML and JSON helpers, and fact storage with history.
"""

from __future__ import annotations

import contextlib
import hashlib
import html
import json
import logging
import re
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from html.parser import HTMLParser
from typing import Any

import httpx
import sqlalchemy as sa

from desk.config import get_settings
from desk.db.schema import fund_facts, job_runs
from desk.guard.pii import redact_text

log = logging.getLogger("desk.ingest")

# A plain, honest user agent with no personal details.
USER_AGENT = "InvestmentSupportDesk/0.1 (non-commercial student project)"


def now() -> datetime:
    return datetime.now(UTC)


class JobFailed(RuntimeError):
    """A check failed: the job stores nothing and is reported to staff."""


# --- polite HTTP -----------------------------------------------------------------


class PoliteClient:
    """GETs with a fixed gap between requests to the same site (1 to 2 seconds)."""

    def __init__(self, delay_seconds: float = 1.5, transport: httpx.BaseTransport | None = None):
        self.delay = delay_seconds
        self._last: dict[str, float] = {}
        self._http = httpx.Client(
            headers={"User-Agent": USER_AGENT},
            timeout=get_settings().http_timeout_seconds,
            follow_redirects=True,
            transport=transport,
        )

    def get(self, url: str, **kwargs: Any) -> httpx.Response:
        host = httpx.URL(url).host
        wait = self.delay - (time.monotonic() - self._last.get(host, 0.0))
        if wait > 0:
            time.sleep(wait)
        try:
            return self._http.get(url, **kwargs)
        finally:
            self._last[host] = time.monotonic()


# --- job run records -------------------------------------------------------------


@dataclass
class RunState:
    summary: dict[str, Any] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)

    def problem(self, text: str) -> None:
        self.problems.append(str(redact_text(text)))
        log.warning("%s", text)


@contextlib.contextmanager
def job_run(engine: sa.Engine, job: str) -> Iterator[RunState]:
    """Record a job run. Status is ok, partial (some items had problems) or failed."""
    with engine.begin() as conn:
        run_id = conn.execute(sa.insert(job_runs).values(job=job).returning(job_runs.c.id)).scalar_one()
    state = RunState()
    status, error = "ok", None
    try:
        yield state
        if state.problems:
            status, error = "partial", "; ".join(state.problems)[:4000]
    except Exception as exc:
        status, error = "failed", str(redact_text(f"{type(exc).__name__}: {exc}"))[:4000]
        log.error("Job %s failed: %s", job, error)
        raise
    finally:
        with engine.begin() as conn:
            conn.execute(
                sa.update(job_runs)
                .where(job_runs.c.id == run_id)
                .values(
                    finished_at=now(),
                    status=status,
                    summary=json.loads(json.dumps(state.summary, default=str)),
                    error=error,
                )
            )
        log.info("Job %s finished: %s %s", job, status, state.summary)


# --- HTML and JSON helpers -------------------------------------------------------

_NEXT_DATA = re.compile(r'(?s)<script id="__NEXT_DATA__"[^>]*>(.*?)</script>')


def next_data(page_html: str) -> dict[str, Any]:
    m = _NEXT_DATA.search(page_html)
    if not m:
        raise JobFailed("page has no __NEXT_DATA__ block")
    return json.loads(m.group(1))


class _TextExtractor(HTMLParser):
    BLOCK = {"p", "div", "br", "li", "ol", "ul", "tr", "h1", "h2", "h3", "h4", "table"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._ol: list[int] = []

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag == "ol":
            self._ol.append(0)
        elif tag == "ul":
            self._ol.append(-1)
        elif tag == "li":
            if self._ol and self._ol[-1] >= 0:
                self._ol[-1] += 1
                self.parts.append(f"\n{self._ol[-1]}. ")
            else:
                self.parts.append("\n- ")
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("ol", "ul") and self._ol:
            self._ol.pop()
        if tag in self.BLOCK and tag != "li":
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def html_to_text(fragment: str) -> str:
    p = _TextExtractor()
    p.feed(html.unescape(fragment) if "&lt;" in fragment else fragment)
    text = "".join(p.parts).replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{2,}(?=(?:\d+\.|-) )", "\n", text)  # no blank lines between list items
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


# --- chunking ----------------------------------------------------------------------

# About 1.3 tokens per English word, so 200 words is about 260 tokens and a
# 60-word overlap is about 80 tokens (architecture.md: 200 to 300 tokens, 80 overlap).
CHUNK_WORDS = 200
OVERLAP_WORDS = 60


def estimate_tokens(text: str) -> int:
    return round(len(text.split()) * 1.3)


def chunk_words(text: str, size: int = CHUNK_WORDS, overlap: int = OVERLAP_WORDS) -> list[str]:
    words = text.split()
    if len(words) <= size:
        return [text.strip()] if words else []
    chunks, start = [], 0
    while start < len(words):
        end = min(start + size, len(words))
        chunks.append(" ".join(words[start:end]))
        if end == len(words):
            break
        start = end - overlap
    return chunks


# --- fund facts with history -------------------------------------------------------


def to_decimal(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value).replace(",", "").strip())
    except Exception:
        return None


def upsert_fact(
    conn: sa.Connection,
    *,
    scheme_code: int,
    fact_type: str,
    value_text: str,
    value_num: Any = None,
    unit: str | None = None,
    as_of: Any = None,
    source: str,
    source_url: str,
    status: str | None = None,
) -> str:
    """Keep one current row per (scheme, fact). Same value: refresh last_checked,
    and keep the current status unless ``status`` is given (so a flag set by a
    check isn't cleared by a refresh). New value: retire the old row as history
    and insert the new one. Returns 'unchanged', 'updated' or 'inserted'."""
    t = fund_facts
    checked = now()
    current = conn.execute(
        sa.select(t.c.id, t.c.value_text, t.c.as_of, t.c.status).where(
            t.c.scheme_code == scheme_code, t.c.fact_type == fact_type, t.c.is_current
        )
    ).first()
    if current and current.value_text == value_text and current.as_of == as_of:
        values = {"last_checked": checked}
        if status:
            values["status"] = status
        conn.execute(sa.update(t).where(t.c.id == current.id).values(**values))
        return "unchanged"
    if current:
        conn.execute(sa.update(t).where(t.c.id == current.id).values(is_current=False, superseded_at=checked))
    conn.execute(
        sa.insert(t).values(
            scheme_code=scheme_code,
            fact_type=fact_type,
            value_text=value_text,
            value_num=to_decimal(value_num),
            unit=unit,
            as_of=as_of,
            source=source,
            source_url=source_url,
            last_checked=checked,
            status=status or "live",
        )
    )
    return "updated" if current else "inserted"
