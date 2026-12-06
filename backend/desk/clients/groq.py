"""Groq chat completions (OpenAI-compatible API) for the orchestrator and agents."""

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
class ChatResult:
    text: str
    model: str
    tokens_in: int | None
    tokens_out: int | None
    latency_ms: int
    raw: dict[str, Any]


class GroqClient:
    def __init__(self, settings: Settings | None = None, transport: httpx.BaseTransport | None = None):
        self.s = settings or get_settings()
        if not self.s.groq_api_key:
            raise ProviderNotConfiguredError("GROQ_API_KEY is required")
        self._http = httpx.Client(
            base_url=self.s.groq_base_url,
            headers={"Authorization": f"Bearer {self.s.groq_api_key.get_secret_value()}"},
            timeout=self.s.groq_timeout_seconds,
            transport=transport,
        )

    def chat(
        self,
        *,
        model: str,
        instructions: str,
        content: Redacted,
        response_format: dict[str, Any] | None = None,
        max_tokens: int | None = None,
        temperature: float = 0.0,
        reasoning_effort: str | None = "low",
    ) -> ChatResult:
        """One call: our fixed ``instructions`` plus redacted ``content``."""
        content = require_redacted(content, "content")
        payload: dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": "system", "content": instructions},
                {"role": "user", "content": str(content)},
            ],
            "temperature": temperature,
        }
        if response_format:
            payload["response_format"] = response_format
        if max_tokens:
            payload["max_tokens"] = max_tokens
        if reasoning_effort:  # gpt-oss models: "low" cut output tokens by more than half in tests
            payload["reasoning_effort"] = reasoning_effort
            payload["reasoning_format"] = "hidden"

        start = time.monotonic()
        r = self._http.post("/chat/completions", json=payload)
        latency = int((time.monotonic() - start) * 1000)
        if r.status_code == 429:
            raise RateLimitedError("groq", retry_after_seconds(r))
        r.raise_for_status()
        body = r.json()
        usage = body.get("usage") or {}
        return ChatResult(
            text=body["choices"][0]["message"].get("content") or "",
            model=body.get("model", model),
            tokens_in=usage.get("prompt_tokens"),
            tokens_out=usage.get("completion_tokens"),
            latency_ms=latency,
            raw=body,
        )
