"""The agent harness (architecture.md 11.1): evidence items, per-question budgets,
step logging to agent_runs, and model calls that return validated JSON.

Agents never call providers directly; they go through ``call_json`` so that every
call is timed, logged with token counts, retried once on bad JSON, and turned
into a clean BusyError when a provider is rate limited or down.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any, TypeVar

import sqlalchemy as sa
from pydantic import BaseModel, ValidationError, model_validator

from desk.clients.base import ProviderUnavailableError, RateLimitedError
from desk.config import Settings, get_settings
from desk.db.schema import agent_runs
from desk.guard.pii import Redacted, redact_text

log = logging.getLogger("desk.agents")
T = TypeVar("T", bound=BaseModel)


class ModelOutput(BaseModel):
    """Base for model JSON outputs: a null value for a field that has a default means
    "not given" (gpt-oss returned "search_query": null for fact questions in testing)."""

    @model_validator(mode="before")
    @classmethod
    def _null_means_default(cls, data):
        if isinstance(data, dict):
            return {
                k: v for k, v in data.items()
                if not (v is None and k in cls.model_fields and not cls.model_fields[k].is_required())
            }  # fmt: skip
        return data


class BusyError(RuntimeError):
    """A provider is rate limited or unavailable: the reply is the polite 'busy' message."""


class BudgetExceeded(RuntimeError):
    """The per-question budget ran out: the reply is 'not covered', never a guess (RG-06)."""


class StepFailed(RuntimeError):
    """A model returned unusable output twice (RV-10)."""


@dataclass(frozen=True)
class Evidence:
    """What every tool returns (architecture.md 7.3)."""

    id: str  # e.g. "fact:123", "nav:118989:2026-12-04", "chunk:<uuid>", "charge:7", "trusted:4"
    text: str  # redacted or official text; passed to models as quoted data
    source_url: str
    title: str
    source_tier: str  # amfi, groww_scheme, groww_help, groww_pricing, trusted_answer, explainer, education
    as_of: date | None = None
    last_checked: date | None = None
    score: float | None = None

    @property
    def date(self) -> date | None:
        return self.as_of or self.last_checked


@dataclass
class Budget:
    """Per question: at most 3 retrieval rounds, 6 tool calls and a time limit."""

    seconds: float
    max_rounds: int = 3
    max_tool_calls: int = 6
    rounds: int = 0
    tool_calls: int = 0
    started: float = field(default_factory=time.monotonic)

    def remaining(self) -> float:
        return self.seconds - (time.monotonic() - self.started)

    def tool(self, name: str) -> None:
        self.tool_calls += 1
        if self.tool_calls > self.max_tool_calls:
            raise BudgetExceeded(f"tool call budget used up at {name}")
        if self.remaining() <= 0:
            raise BudgetExceeded("time budget used up")

    def round(self) -> None:
        self.rounds += 1
        if self.rounds > self.max_rounds:
            raise BudgetExceeded("retrieval round budget used up")


@dataclass
class AgentContext:
    engine: sa.Engine
    request_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    question_id: uuid.UUID | None = None
    is_eval: bool = False
    settings: Settings = field(default_factory=get_settings)
    budget: Budget | None = None
    groq: Any = None
    gemini: Any = None
    embedder: Any = None
    qdrant: Any = None
    progress: Callable[[str], None] = lambda step: None
    tokens: dict[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.budget is None:
            self.budget = Budget(seconds=self.settings.question_budget_seconds)


def record_run(
    ctx: AgentContext,
    *,
    agent: str,
    step: str,
    model: str | None = None,
    input_text: str | None = None,
    tools: list | None = None,
    evidence_ids: list[str] | None = None,
    gate_results: dict | None = None,
    tokens_in: int | None = None,
    tokens_out: int | None = None,
    latency_ms: int | None = None,
    status: str = "ok",
    error: str | None = None,
) -> None:
    """One agent_runs row per step. Text is redacted again here, as a last guard."""
    if tokens_in or tokens_out:
        ctx.tokens[agent] = ctx.tokens.get(agent, 0) + (tokens_in or 0) + (tokens_out or 0)
    try:
        with ctx.engine.begin() as conn:
            conn.execute(
                sa.insert(agent_runs).values(
                    request_id=ctx.request_id,
                    question_id=ctx.question_id,
                    agent=agent,
                    step=step,
                    model=model,
                    input_redacted=str(redact_text(input_text))[:4000] if input_text else None,
                    tools=json.loads(json.dumps(tools or [], default=str)),
                    evidence_ids=evidence_ids or [],
                    gate_results=json.loads(json.dumps(gate_results or {}, default=str)),
                    tokens_in=tokens_in,
                    tokens_out=tokens_out,
                    latency_ms=latency_ms,
                    status=status,
                    error=str(redact_text(error))[:2000] if error else None,
                    is_eval=ctx.is_eval,
                )
            )
    except Exception as exc:  # logging must never break a reply
        log.warning("agent_runs insert failed: %s", type(exc).__name__)


def _parse(text: str, schema: type[T]) -> T:
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`").removeprefix("json").strip()
    return schema.model_validate(json.loads(text))


def call_json(
    ctx: AgentContext,
    *,
    agent: str,
    step: str,
    model: str,
    instructions: str,
    content: Redacted,
    schema: type[T],
    max_tokens: int = 800,
    reasoning_effort: str | None = "low",
) -> T:
    """Groq call returning a validated model. Invalid JSON: retry once (RV-10).
    429: wait for retry-after if short, retry once; otherwise BusyError (PV-01)."""
    retried_429 = False
    last_error = None
    for attempt in (1, 2):
        if ctx.budget and ctx.budget.remaining() <= 0:
            raise BudgetExceeded("time budget used up before a model call")
        start = time.monotonic()
        try:
            result = ctx.groq.chat(
                model=model,
                instructions=instructions,
                content=content,
                response_format={"type": "json_object"},
                max_tokens=max_tokens,
                reasoning_effort=reasoning_effort,
            )
        except RateLimitedError as exc:
            record_run(
                ctx,
                agent=agent,
                step=step,
                model=model,
                input_text=content,
                status="rate_limited",
                latency_ms=int((time.monotonic() - start) * 1000),
                error=str(exc),
            )
            wait = exc.retry_after
            if not retried_429 and wait is not None and wait <= ctx.settings.max_retry_after_seconds:
                retried_429 = True
                time.sleep(wait)
                continue
            raise BusyError(f"{model} rate limited") from exc
        except Exception as exc:  # timeouts, 5xx, network
            record_run(
                ctx,
                agent=agent,
                step=step,
                model=model,
                input_text=content,
                status="error",
                latency_ms=int((time.monotonic() - start) * 1000),
                error=f"{type(exc).__name__}",
            )
            raise BusyError(f"{model} failed: {type(exc).__name__}") from exc
        try:
            parsed = _parse(result.text, schema)
        except (json.JSONDecodeError, ValidationError, ValueError) as exc:
            last_error = exc
            record_run(
                ctx,
                agent=agent,
                step=step,
                model=model,
                input_text=content,
                status="retry",
                tokens_in=result.tokens_in,
                tokens_out=result.tokens_out,
                latency_ms=result.latency_ms,
                error=f"invalid output: {type(exc).__name__}: {str(exc)[:200]} | output: {result.text[:300]}",
            )
            if attempt == 2:
                break
            continue
        record_run(
            ctx,
            agent=agent,
            step=step,
            model=result.model,
            input_text=content,
            gate_results={"output": parsed.model_dump()},
            tokens_in=result.tokens_in,
            tokens_out=result.tokens_out,
            latency_ms=result.latency_ms,
        )
        return parsed
    raise StepFailed(f"{agent}.{step} returned invalid output twice") from last_error


def call_gemini_json(
    ctx: AgentContext, *, agent: str, step: str, instructions: str, content: Redacted, schema: type[T]
) -> T:
    """Gemini call (with its own fallback model). Unavailable: BusyError (RV-09)."""
    for attempt in (1, 2):
        start = time.monotonic()
        try:
            result = ctx.gemini.generate(instructions=instructions, content=content)
        except (RateLimitedError, ProviderUnavailableError) as exc:
            record_run(
                ctx,
                agent=agent,
                step=step,
                model="gemini",
                input_text=content,
                status="rate_limited",
                latency_ms=int((time.monotonic() - start) * 1000),
                error=str(exc),
            )
            raise BusyError("reviewer unavailable") from exc
        except Exception as exc:
            record_run(
                ctx,
                agent=agent,
                step=step,
                model="gemini",
                input_text=content,
                status="error",
                latency_ms=int((time.monotonic() - start) * 1000),
                error=type(exc).__name__,
            )
            raise BusyError("reviewer failed") from exc
        try:
            parsed = _parse(result.text, schema)
        except (json.JSONDecodeError, ValidationError, ValueError) as exc:
            record_run(
                ctx,
                agent=agent,
                step=step,
                model=result.model,
                input_text=content,
                status="retry",
                tokens_in=result.tokens_in,
                tokens_out=result.tokens_out,
                latency_ms=result.latency_ms,
                error=f"invalid output: {type(exc).__name__}: {str(exc)[:200]} | output: {result.text[:300]}",
            )
            if attempt == 2:
                raise StepFailed(f"{agent}.{step} returned invalid output twice") from exc
            continue
        record_run(
            ctx,
            agent=agent,
            step=step,
            model=result.model,
            input_text=content,
            gate_results={"output": parsed.model_dump(), "fallback_model": result.used_fallback},
            tokens_in=result.tokens_in,
            tokens_out=result.tokens_out,
            latency_ms=result.latency_ms,
        )
        return parsed
    raise StepFailed(f"{agent}.{step} failed")
