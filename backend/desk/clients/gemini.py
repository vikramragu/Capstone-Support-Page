"""Google Gemini for the Reviewer Agent, with the fallback model on HTTP 429.

On the free tier, Google may use content to improve its products, so only
redacted text is ever sent (architecture.md 10.2).
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import httpx

from desk.clients.base import (
    ProviderNotConfiguredError,
    ProviderUnavailableError,
    RateLimitedError,
    require_redacted,
    retry_after_seconds,
)
from desk.config import Settings, get_settings
from desk.guard.pii import Redacted


@dataclass
class GeminiResult:
    text: str
    model: str
    tokens_in: int | None
    tokens_out: int | None
    latency_ms: int
    used_fallback: bool


# After the main model fails, skip it for this long and go straight to the fallback,
# so an overloaded main model doesn't add a 15-second wait to every review.
MAIN_MODEL_COOLDOWN_SECONDS = 600
_main_failed_at: float | None = None


class GeminiClient:
    def __init__(self, settings: Settings | None = None, transport: httpx.BaseTransport | None = None):
        self.s = settings or get_settings()
        if not self.s.gemini_api_key:
            raise ProviderNotConfiguredError("GEMINI_API_KEY is required")
        self._http = httpx.Client(
            base_url=self.s.gemini_base_url,
            headers={"x-goog-api-key": self.s.gemini_api_key.get_secret_value()},
            timeout=self.s.gemini_timeout_seconds,
            transport=transport,
        )

    def _call(self, model: str, instructions: str, content: str, json_output: bool) -> httpx.Response:
        payload: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": instructions}]},
            "contents": [{"role": "user", "parts": [{"text": content}]}],
            "generationConfig": {"temperature": 0},
        }
        if json_output:
            payload["generationConfig"]["responseMimeType"] = "application/json"
        return self._http.post(f"/models/{model}:generateContent", json=payload)

    def generate(self, *, instructions: str, content: Redacted, json_output: bool = True) -> GeminiResult:
        """Try the main model, then the fallback model.

        The fallback is used when the main model is rate limited (429), overloaded
        or failing (5xx, e.g. 503 "high demand", seen on 6 Dec 2026) or times out.
        If both are unavailable, raise ProviderUnavailableError so the caller can
        fail closed (edge case RV-09).
        """
        global _main_failed_at
        content = require_redacted(content, "content")
        last_retry: float | None = None
        reasons: list[str] = []
        models_to_try = [(self.s.gemini_model, False), (self.s.gemini_fallback_model, True)]
        if _main_failed_at is not None and time.monotonic() - _main_failed_at < MAIN_MODEL_COOLDOWN_SECONDS:
            models_to_try = models_to_try[1:]  # main model is cooling down
        for model, is_fallback in models_to_try:
            start = time.monotonic()
            try:
                r = self._call(model, instructions, str(content), json_output)
            except httpx.TimeoutException:
                reasons.append(f"{model}: timeout")
                if not is_fallback:
                    _main_failed_at = time.monotonic()
                continue
            except httpx.TransportError as exc:
                reasons.append(f"{model}: {type(exc).__name__}")
                if not is_fallback:
                    _main_failed_at = time.monotonic()
                continue
            latency = int((time.monotonic() - start) * 1000)
            if r.status_code == 429:
                last_retry = retry_after_seconds(r)
                reasons.append(f"{model}: 429")
                if not is_fallback:
                    _main_failed_at = time.monotonic()
                continue
            if r.status_code >= 500:
                reasons.append(f"{model}: {r.status_code}")
                if not is_fallback:
                    _main_failed_at = time.monotonic()
                continue
            r.raise_for_status()
            if not is_fallback:
                _main_failed_at = None  # main model is healthy again
            body = r.json()
            parts = body["candidates"][0]["content"]["parts"]
            usage = body.get("usageMetadata") or {}
            return GeminiResult(
                text="".join(p.get("text", "") for p in parts),
                model=model,
                tokens_in=usage.get("promptTokenCount"),
                tokens_out=usage.get("candidatesTokenCount"),
                latency_ms=latency,
                used_fallback=is_fallback,
            )
        if all(x.endswith(": 429") for x in reasons):
            raise RateLimitedError("gemini", last_retry)
        raise ProviderUnavailableError("gemini", reasons)
