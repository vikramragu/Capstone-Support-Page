"""Logging that can only ever write redacted text.

Every log record passes through the PII guard before any handler formats it,
including messages from libraries (uvicorn, httpx). Raw request bodies are
never logged by our code; this filter is the safety net if something slips.
"""

from __future__ import annotations

import logging

from desk.guard.pii import redact_text


class PIIRedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # a broken format string must not leak the raw args
            message = f"{record.msg!s} (unformattable args)"
        record.msg = str(redact_text(message))
        record.args = None
        # Tracebacks are normally formatted after filters run, by whichever
        # formatter the handler has. Format and redact them here instead, so the
        # protection does not depend on the handler's formatter.
        if record.exc_info:
            if not record.exc_text:
                record.exc_text = logging.Formatter().formatException(record.exc_info)
            record.exc_info = None
        if record.exc_text:
            record.exc_text = str(redact_text(record.exc_text))
        if record.stack_info:
            record.stack_info = str(redact_text(record.stack_info))
        return True


class _RedactingFormatter(logging.Formatter):
    """Also redacts tracebacks, which are formatted after filters run."""

    def formatException(self, ei) -> str:  # noqa: N802 (logging API name)
        return str(redact_text(super().formatException(ei)))


def setup_logging(level: int = logging.INFO) -> None:
    """Install the filter on every handler of the root logger (idempotent)."""
    root = logging.getLogger()
    if not root.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(_RedactingFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        root.addHandler(handler)
    for handler in root.handlers:
        if not any(isinstance(f, PIIRedactingFilter) for f in handler.filters):
            handler.addFilter(PIIRedactingFilter())
    root.setLevel(level)
