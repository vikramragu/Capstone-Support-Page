"""Cloudflare Workers AI embeddings (@cf/baai/bge-m3, 1,024 dimensions)."""

from __future__ import annotations

import httpx

from desk.clients.base import (
    ProviderNotConfiguredError,
    RateLimitedError,
    require_all_redacted,
    retry_after_seconds,
)
from desk.config import Settings, get_settings
from desk.guard.pii import Redacted

BATCH_SIZE = 100


class EmbeddingClient:
    def __init__(self, settings: Settings | None = None, transport: httpx.BaseTransport | None = None):
        self.s = settings or get_settings()
        if not (self.s.cloudflare_account_id and self.s.cloudflare_api_token):
            raise ProviderNotConfiguredError("CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN are required")
        self._http = httpx.Client(
            base_url=f"https://api.cloudflare.com/client/v4/accounts/{self.s.cloudflare_account_id}",
            headers={"Authorization": f"Bearer {self.s.cloudflare_api_token.get_secret_value()}"},
            timeout=self.s.http_timeout_seconds,
            transport=transport,
        )

    def embed(self, texts: list[Redacted]) -> list[list[float]]:
        texts = require_all_redacted(texts)
        vectors: list[list[float]] = []
        for i in range(0, len(texts), BATCH_SIZE):
            batch = [str(t) for t in texts[i : i + BATCH_SIZE]]
            r = self._http.post(f"/ai/run/{self.s.embedding_model}", json={"text": batch})
            if r.status_code == 429:
                raise RateLimitedError("cloudflare", retry_after_seconds(r))
            r.raise_for_status()
            body = r.json()
            if not body.get("success"):
                raise RuntimeError(f"Cloudflare error: {body.get('errors')}")
            vectors.extend(body["result"]["data"])
        for v in vectors:
            if len(v) != self.s.embedding_dim:
                raise RuntimeError(f"Expected {self.s.embedding_dim} dimensions, got {len(v)}")
        return vectors
