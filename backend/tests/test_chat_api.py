"""The chat endpoint's concurrency cap (phase 8): no database or models needed."""

import json
import threading
from types import SimpleNamespace

from fastapi.testclient import TestClient

import desk.api.chat as chat
from desk.api.deps import get_desk
from desk.api.main import app


class FakeDesk:
    def answer(self, message, **kw):
        return SimpleNamespace(ok=True, public=lambda: {"text": f"echo: {message}", "reply_type": "greeting"})


def _events(resp) -> list[dict]:
    return [json.loads(line[6:]) for line in resp.text.splitlines() if line.startswith("data: ")]


def test_busy_when_every_slot_is_answering(monkeypatch):
    monkeypatch.setattr(chat, "_running", threading.BoundedSemaphore(1))
    app.dependency_overrides[get_desk] = lambda: FakeDesk()
    try:
        client = TestClient(app)
        body = {"session_id": "test-session-cap", "message": "hello"}

        assert chat._running.acquire(blocking=False)  # one question is being answered
        busy = _events(client.post("/chat", json=body))
        assert busy == [{"type": "error", "reason": "unavailable", "message": chat.BUSY_MESSAGE}]

        chat._running.release()  # that question finished
        first = _events(client.post("/chat", json=body))
        assert first[-1]["type"] == "reply"
        second = _events(client.post("/chat", json=body))  # the slot was given back
        assert second[-1]["type"] == "reply"
    finally:
        app.dependency_overrides.pop(get_desk, None)
