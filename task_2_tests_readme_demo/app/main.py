"""Task 2 FastAPI application entrypoint."""

from __future__ import annotations

import json
import time
import uuid
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles

from .auth import get_current_user
from .config import BASE_DIR, settings
from .database import get_connection, init_db
from .llm import stream_llm_reply
from .rate_limiter import SlidingWindowRateLimiter
from .schemas import ChatRequest, MessageOut, SessionCreate, SessionOut, UsageOut

rate_limiter = SlidingWindowRateLimiter(
    max_requests=settings.rate_limit_max_requests,
    window_seconds=settings.rate_limit_window_seconds,
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title=settings.app_name, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-API-Key", "Authorization"],
    expose_headers=["Retry-After", "X-RateLimit-Remaining"],
)


def _get_owned_session(session_id: str, user_id: str) -> dict:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT id, user_id, title, created_at FROM sessions WHERE id = ? AND user_id = ?",
            (session_id, user_id),
        ).fetchone()
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Session not found.",
        )
    return dict(row)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "task2-ai-chat"}


@app.get("/api/sessions", response_model=list[SessionOut])
def list_sessions(user_id: str = Depends(get_current_user)) -> list[dict]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT s.id, s.title, s.created_at,
                   COUNT(m.id) AS message_count
            FROM sessions s
            LEFT JOIN messages m ON m.session_id = s.id
            WHERE s.user_id = ?
            GROUP BY s.id
            ORDER BY s.created_at DESC
            """,
            (user_id,),
        ).fetchall()
    return [dict(r) for r in rows]


@app.post("/api/sessions", response_model=SessionOut, status_code=status.HTTP_201_CREATED)
def create_session(
    payload: SessionCreate,
    user_id: str = Depends(get_current_user),
) -> dict:
    session_id = str(uuid.uuid4())
    title = payload.title.strip()
    created_at = time.time()
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO sessions (id, user_id, title, created_at) VALUES (?, ?, ?, ?)",
            (session_id, user_id, title, created_at),
        )
    return {
        "id": session_id,
        "title": title,
        "created_at": created_at,
        "message_count": 0,
    }


@app.get("/api/sessions/{session_id}/messages", response_model=list[MessageOut])
def list_messages(
    session_id: str,
    user_id: str = Depends(get_current_user),
) -> list[dict]:
    _get_owned_session(session_id, user_id)
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, role, content, tokens, created_at
            FROM messages
            WHERE session_id = ?
            ORDER BY created_at ASC
            """,
            (session_id,),
        ).fetchall()
    return [dict(r) for r in rows]


@app.delete("/api/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_session(
    session_id: str,
    user_id: str = Depends(get_current_user),
) -> None:
    _get_owned_session(session_id, user_id)
    with get_connection() as conn:
        conn.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
        conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))


@app.post("/api/sessions/{session_id}/chat/stream")
async def stream_chat(
    session_id: str,
    payload: ChatRequest,
    request: Request,
    user_id: str = Depends(get_current_user),
):
    remaining = rate_limiter.check(user_id)
    session = _get_owned_session(session_id, user_id)

    with get_connection() as conn:
        history_rows = conn.execute(
            "SELECT role, content FROM messages WHERE session_id = ? ORDER BY created_at ASC",
            (session_id,),
        ).fetchall()
        history = [dict(r) for r in history_rows]

        if len(history) == 0 and session["title"] == "New Chat":
            conn.execute(
                "UPDATE sessions SET title = ? WHERE id = ?",
                (payload.message.strip()[:40], session_id),
            )

        user_tokens = max(1, len(payload.message.split()))
        conn.execute(
            "INSERT INTO messages (id, session_id, role, content, tokens, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (str(uuid.uuid4()), session_id, "user", payload.message, user_tokens, time.time()),
        )

    async def event_generator() -> AsyncGenerator[str, None]:
        chunks: list[str] = []
        try:
            async for chunk in stream_llm_reply(payload.message, history):
                if await request.is_disconnected():
                    break
                chunks.append(chunk)
                yield f"data: {json.dumps({'type': 'token', 'content': chunk})}\n\n"
        except Exception as exc:
            yield f"data: {json.dumps({'type': 'error', 'detail': str(exc)})}\n\n"
            return

        full_reply = "".join(chunks).strip()
        assistant_tokens = max(1, len(full_reply.split()))
        with get_connection() as conn:
            conn.execute(
                "INSERT INTO messages (id, session_id, role, content, tokens, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    str(uuid.uuid4()),
                    session_id,
                    "assistant",
                    full_reply,
                    assistant_tokens,
                    time.time(),
                ),
            )
        yield f"data: {json.dumps({'type': 'done', 'tokens': assistant_tokens})}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-RateLimit-Remaining": str(remaining),
        },
    )


@app.get("/api/usage", response_model=UsageOut)
def get_usage(user_id: str = Depends(get_current_user)) -> dict:
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT COUNT(DISTINCT s.id) AS total_sessions,
                   COUNT(m.id) AS total_messages,
                   COALESCE(SUM(m.tokens), 0) AS total_tokens
            FROM sessions s
            LEFT JOIN messages m ON m.session_id = s.id
            WHERE s.user_id = ?
            """,
            (user_id,),
        ).fetchone()
    total_tokens = int(row["total_tokens"])
    cost = round((total_tokens / 1000.0) * settings.cost_per_1k_tokens_usd, 6)
    return {
        "user_id": user_id,
        "total_sessions": int(row["total_sessions"]),
        "total_messages": int(row["total_messages"]),
        "total_tokens": total_tokens,
        "estimated_cost_usd": cost,
    }


frontend_dir = BASE_DIR / "frontend"
if frontend_dir.exists():
    app.mount("/", StaticFiles(directory=str(frontend_dir), html=True), name="frontend")
