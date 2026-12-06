"""The clients refuse unredacted text and send only redacted text (mocked HTTP)."""

import json

import httpx
import pytest

from desk.clients import (
    EmbeddingClient,
    GeminiClient,
    GroqClient,
    ProviderUnavailableError,
    RateLimitedError,
    UnredactedTextError,
)
from desk.config import Settings
from desk.guard import redact_text

PAN = "ABCPE1234F"


@pytest.fixture(autouse=True)
def _reset_gemini_cooldown():
    import desk.clients.gemini as g

    g._main_failed_at = None
    yield
    g._main_failed_at = None


def settings() -> Settings:
    return Settings(
        _env_file=None,
        groq_api_key="test-groq",
        gemini_api_key="test-gemini",
        cloudflare_account_id="acc",
        cloudflare_api_token="test-cf",
    )


class Recorder:
    def __init__(self, responder):
        self.requests: list[httpx.Request] = []
        self.responder = responder

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.responder(request)

    def bodies(self) -> str:
        return " ".join(r.content.decode() for r in self.requests)


def groq_ok(_):
    return httpx.Response(
        200,
        json={
            "model": "openai/gpt-oss-20b",
            "choices": [{"message": {"content": "{}"}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 2},
        },
    )


def test_groq_rejects_unredacted_text():
    rec = Recorder(groq_ok)
    client = GroqClient(settings(), transport=httpx.MockTransport(rec))
    with pytest.raises(UnredactedTextError):
        client.chat(model="m", instructions="x", content=f"my PAN is {PAN}")
    assert rec.requests == []  # nothing left the process


def test_groq_sends_only_redacted_text():
    rec = Recorder(groq_ok)
    client = GroqClient(settings(), transport=httpx.MockTransport(rec))
    result = client.chat(model="m", instructions="route", content=redact_text(f"my PAN is {PAN}"))
    assert PAN not in rec.bodies() and "[PAN]" in rec.bodies()
    assert result.tokens_in == 10


def test_groq_429_raises_rate_limited():
    client = GroqClient(
        settings(), transport=httpx.MockTransport(lambda r: httpx.Response(429, headers={"retry-after": "7"}))
    )
    with pytest.raises(RateLimitedError) as e:
        client.chat(model="m", instructions="x", content=redact_text("hi"))
    assert e.value.retry_after == 7


def gemini_ok(model):
    return httpx.Response(
        200,
        json={
            "candidates": [{"content": {"parts": [{"text": '{"ok": true}'}]}}],
            "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 1},
        },
    )


def test_gemini_falls_back_on_429_then_fails_closed():
    s = settings()
    calls = []

    def responder(request):
        calls.append(request.url.path)
        if s.gemini_model in request.url.path:
            return httpx.Response(429)
        return gemini_ok(request)

    client = GeminiClient(s, transport=httpx.MockTransport(responder))
    result = client.generate(instructions="review", content=redact_text("reply text"))
    assert result.used_fallback and result.model == s.gemini_fallback_model

    limited = GeminiClient(s, transport=httpx.MockTransport(lambda r: httpx.Response(429)))
    with pytest.raises(RateLimitedError):
        limited.generate(instructions="review", content=redact_text("reply text"))


def test_gemini_rejects_unredacted_text():
    client = GeminiClient(settings(), transport=httpx.MockTransport(gemini_ok))
    with pytest.raises(UnredactedTextError):
        client.generate(instructions="review", content="plain str")


def test_embeddings_reject_unredacted_and_check_dimensions():
    rec = Recorder(
        lambda r: httpx.Response(
            200,
            json={
                "success": True,
                "result": {"data": [[0.0] * 1024 for _ in json.loads(r.content)["text"]]},
            },
        )
    )
    client = EmbeddingClient(settings(), transport=httpx.MockTransport(rec))
    with pytest.raises(UnredactedTextError):
        client.embed([f"PAN {PAN}"])
    vectors = client.embed([redact_text(f"PAN {PAN}")])
    assert len(vectors[0]) == 1024
    assert PAN not in rec.bodies()

    wrong = EmbeddingClient(
        settings(),
        transport=httpx.MockTransport(
            lambda r: httpx.Response(200, json={"success": True, "result": {"data": [[0.0] * 384]}})
        ),
    )
    with pytest.raises(RuntimeError, match="1024"):
        wrong.embed([redact_text("x")])


def test_gemini_falls_back_on_503_and_timeout():
    s = settings()

    def overloaded(request):
        if s.gemini_model in request.url.path:
            return httpx.Response(503, json={"error": {"status": "UNAVAILABLE"}})
        return gemini_ok(request)

    result = GeminiClient(s, transport=httpx.MockTransport(overloaded)).generate(
        instructions="review", content=redact_text("reply")
    )
    assert result.used_fallback

    def slow_main(request):
        if s.gemini_model in request.url.path:
            raise httpx.ReadTimeout("timed out", request=request)
        return gemini_ok(request)

    result = GeminiClient(s, transport=httpx.MockTransport(slow_main)).generate(
        instructions="review", content=redact_text("reply")
    )
    assert result.used_fallback


def test_gemini_both_down_raises_unavailable():
    client = GeminiClient(settings(), transport=httpx.MockTransport(lambda r: httpx.Response(503)))
    with pytest.raises(ProviderUnavailableError):
        client.generate(instructions="review", content=redact_text("reply"))
