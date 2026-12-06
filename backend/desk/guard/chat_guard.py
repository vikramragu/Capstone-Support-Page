"""Chat guard: limits that run before any model call (edge cases IN-01 to IN-05).

Rate limits are kept in memory per visitor, which is enough for the single
backend instance this project runs on Railway (architecture.md 8).
"""

from __future__ import annotations

import re
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass

from desk.config import Settings, get_settings


@dataclass(frozen=True)
class GuardResult:
    ok: bool
    reason: str | None = None  # empty, too_long, rate_limited
    message: str | None = None


class RateLimiter:
    def __init__(self, per_minute: int, per_day: int):
        self.per_minute, self.per_day = per_minute, per_day
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] > 86400:
                hits.popleft()
            last_minute = sum(1 for t in hits if now - t < 60)
            if last_minute >= self.per_minute or len(hits) >= self.per_day:
                return False
            hits.append(now)
            return True


class ChatGuard:
    def __init__(self, settings: Settings | None = None):
        self.s = settings or get_settings()
        self.limiter = RateLimiter(self.s.chat_per_minute, self.s.chat_per_day)

    def check(self, visitor: str, message: str) -> GuardResult:
        if not message or not message.strip():
            return GuardResult(False, "empty", "Please type a question.")  # IN-01
        if len(message) > self.s.chat_max_chars:
            return GuardResult(
                False, "too_long", f"Please keep your question under {self.s.chat_max_chars} characters."
            )  # IN-02
        if not self.limiter.allow(visitor):
            return GuardResult(
                False, "rate_limited", "You've sent a lot of questions. Please try again later."
            )  # IN-04
        return GuardResult(True)


def has_words(text: str) -> bool:
    """IN-05: emojis only or random characters get a short reply with no model call."""
    return bool(re.search(r"[A-Za-zऀ-ॿ]{2,}", text))


def normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())
