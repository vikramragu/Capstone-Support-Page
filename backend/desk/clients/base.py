"""Shared pieces for the outside-service clients.

Every client accepts user-derived text only as ``Redacted`` (from the PII guard).
Our own fixed prompts are plain ``str`` and are passed separately as instructions.
"""

from __future__ import annotations

from collections.abc import Iterable

import httpx

from desk.guard.pii import Redacted


class UnredactedTextError(TypeError):
    """Raised when text that has not passed the PII guard is sent to an outside service."""


class RateLimitedError(RuntimeError):
    def __init__(self, provider: str, retry_after: float | None):
        super().__init__(f"{provider} rate limit (retry after {retry_after}s)")
        self.provider = provider
        self.retry_after = retry_after


class ProviderNotConfiguredError(RuntimeError):
    pass


class ProviderUnavailableError(RuntimeError):
    """Every model of a provider failed (overloaded, erroring or timing out)."""

    def __init__(self, provider: str, reasons: list[str]):
        super().__init__(f"{provider} unavailable: {', '.join(reasons)}")
        self.provider = provider
        self.reasons = reasons


def require_redacted(value: object, what: str = "text") -> Redacted:
    if not isinstance(value, Redacted):
        raise UnredactedTextError(
            f"{what} must pass the PII guard first (desk.guard.redact); got {type(value).__name__}"
        )
    return value


def require_all_redacted(values: Iterable[object], what: str = "texts") -> list[Redacted]:
    return [require_redacted(v, what) for v in values]


def retry_after_seconds(response: httpx.Response) -> float | None:
    value = response.headers.get("retry-after")
    try:
        return float(value) if value is not None else None
    except ValueError:
        return None
