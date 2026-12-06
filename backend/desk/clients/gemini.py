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


class GeminiClient:
    def __init__(self, settings: Settings | None = None, transport: httpx.BaseTransport | None = None):
        self.s = settings or get_settings()
        if not self.s.gemini_api_key:
            raise ProviderNotConfiguredError("GEMINI_API_KEY is required")
        self._http = httpx.Client(
            base_url=self.s.gemini_base_url,
            headers={"x-goog-api-key": self.s.gemini_api_key.get_secret_value()},
            timeout=self.s.http_timeout_seconds,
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
        """Try the main model; on 429 try the fallback; if both are limited, raise
        RateLimitedError so the caller can fail closed (edge case RV-09)."""
        content = require_redacted(content, "content")
        last_retry: float | None = None
        for model, is_fallback in ((self.s.gemini_model, False), (self.s.gemini_fallback_model, True)):
            start = time.monotonic()
            r = self._call(model, instructions, str(content), json_output)
            latency = int((time.monotonic() - start) * 1000)
            if r.status_code == 429:
                last_retry = retry_after_seconds(r)
                continue
            r.raise_for_status()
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
        raise RateLimitedError("gemini", last_retry)
