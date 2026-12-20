"""Ask the Agent: POST /chat streams progress steps by server-sent events, then the
reply, which is sent only after the reviewer passes it (RV-11)."""

from __future__ import annotations

import json
import queue
import threading

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from desk.agents.pipeline import Desk
from desk.api.auth import client_key, verify_token
from desk.api.deps import get_desk
from desk.api.staff_data import public_suggestions
from desk.config import get_settings
from desk.db.schema import questions, replies

router = APIRouter(prefix="/chat", tags=["chat"])

BUSY_MESSAGE = "Many people are asking right now. Please try again in a moment."
_running: threading.BoundedSemaphore | None = None
_running_lock = threading.Lock()


def _slots() -> threading.BoundedSemaphore:
    """How many questions may be answered at the same time (settings.chat_max_concurrent)."""
    global _running
    with _running_lock:
        if _running is None:
            _running = threading.BoundedSemaphore(max(1, get_settings().chat_max_concurrent))
        return _running


class ChatRequest(BaseModel):
    session_id: str = Field(min_length=8, max_length=64)
    message: str = Field(max_length=5000)  # the guard applies the real limit with a polite reply
    is_tap: bool = False  # sent by a suggested-question chip (FE-10, FE-12)


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


def _check_access(authorization: str | None) -> None:
    if not get_settings().chat_public:  # AC-04
        token = (authorization or "").split(" ", 1)[-1]
        if not verify_token(token):
            raise HTTPException(401, "Sign in required")


@router.post("")
def chat(
    body: ChatRequest,
    request: Request,
    desk: Desk = Depends(get_desk),
    authorization: str | None = Header(default=None),
):
    _check_access(authorization)
    visitor = client_key(request)
    slots = _slots()
    if not slots.acquire(blocking=False):  # every slot is answering a question already
        busy = _sse({"type": "error", "reason": "unavailable", "message": BUSY_MESSAGE})
        return StreamingResponse(iter([busy]), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})
    events: queue.Queue = queue.Queue()

    def run() -> None:
        try:
            answer = desk.answer(
                body.message,
                session_id=body.session_id,
                visitor=visitor,
                is_tap=body.is_tap,
                progress=lambda step: events.put({"type": "progress", "step": step}),
            )
            if answer.ok:
                events.put({"type": "reply", **answer.public()})
            else:
                events.put({"type": "error", "reason": answer.error, "message": answer.text})
        except Exception:  # never leak internals or text to the client
            events.put({"type": "error", "reason": "unavailable", "message": "Something went wrong. Please try again."})
        finally:
            slots.release()
            events.put(None)

    threading.Thread(target=run, daemon=True).start()

    def stream():
        while (event := events.get()) is not None:
            yield _sse(event)

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@router.get("/sessions/{session_id}/replies")
def session_replies(session_id: str, desk: Desk = Depends(get_desk), authorization: str | None = Header(default=None)):
    """Lets an open chat show staff corrections or withdrawals (FE-03, problem-statement.md 15)."""
    _check_access(authorization)
    with desk.engine.connect() as conn:
        rows = conn.execute(
            sa.select(replies.c.id, replies.c.review_status, replies.c.edited_text, replies.c.version)
            .join(questions, questions.c.id == replies.c.question_id)
            .where(questions.c.session_id == session_id)
            .order_by(replies.c.created_at)
        ).all()
    return [
        {
            "reply_id": str(r.id),
            "status": r.review_status,
            # An edit stays visible after a later approve; a rejection withdraws the reply instead.
            "updated_text": r.edited_text if r.edited_text and r.review_status != "rejected" else None,
            "withdrawn": r.review_status == "rejected",
            "version": r.version,
        }
        for r in rows
    ]


@router.get("/suggestions")
def suggestions(desk: Desk = Depends(get_desk), authorization: str | None = Header(default=None)) -> dict:
    """Starter questions for an empty chat and "Most asked this week" (architecture.md 3)."""
    _check_access(authorization)
    with desk.engine.connect() as conn:
        out = public_suggestions(conn, desk.settings.repeat_threshold)
    return {**out, "max_chars": desk.settings.chat_max_chars}
