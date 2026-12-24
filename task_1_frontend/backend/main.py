"""Task 1 standalone FastAPI streaming backend with CORS, API-key auth,
SQLite session storage, and rate limiting.
"""

from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import time
import uuid
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncGenerator

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = os.getenv("DATABASE_URL", f"sqlite:///{BASE_DIR / 'task1_chat.db'}").replace(
    "sqlite:///", ""
)

RATE_LIMIT_MAX = int(os.getenv("RATE_LIMIT_MAX_REQUESTS", "5"))
RATE_LIMIT_WINDOW = int(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60"))


def _parse_api_keys() -> dict[str, str]:
    raw = os.getenv("APP_API_KEYS", "dev-alice-key:alice,dev-bob-key:bob")
    mapping: dict[str, str] = {}
    for entry in raw.split(","):
        entry = entry.strip()
        if ":" in entry:
            key, user_id = entry.split(":", 1)
            mapping[key.strip()] = user_id.strip()
    return mapping


def _parse_cors_origins() -> list[str]:
    raw = os.getenv(
        "CORS_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000,"
        "http://localhost:5500,http://127.0.0.1:5500,"
        "http://localhost:8000,http://127.0.0.1:8000",
    )
    return [o.strip() for o in raw.split(",") if o.strip()]


API_KEYS = _parse_api_keys()
_rate_buckets: dict[str, deque[float]] = defaultdict(deque)


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                title TEXT NOT NULL,
                created_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS messages (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                tokens INTEGER DEFAULT 0,
                created_at REAL NOT NULL,
                FOREIGN KEY (session_id) REFERENCES sessions (id) ON DELETE CASCADE
            );
            """
        )


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title="Task 1 - AI Chat Streaming API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_parse_cors_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-API-Key", "Authorization"],
    expose_headers=["Retry-After", "X-RateLimit-Remaining"],
)


def get_current_user(x_api_key: str | None = Header(default=None, alias="X-API-Key")) -> str:
    if not x_api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-API-Key header. Open Settings and enter your API key.",
        )
    user_id = API_KEYS.get(x_api_key)
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key. Check the key configured in Settings.",
        )
    return user_id


def enforce_rate_limit(user_id: str) -> int:
    now = time.time()
    bucket = _rate_buckets[user_id]
    while bucket and (now - bucket[0]) >= RATE_LIMIT_WINDOW:
        bucket.popleft()
    if len(bucket) >= RATE_LIMIT_MAX:
        retry_after = max(1, int(RATE_LIMIT_WINDOW - (now - bucket[0])))
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit exceeded ({RATE_LIMIT_MAX} requests per {RATE_LIMIT_WINDOW}s). Try again in {retry_after}s.",
            headers={"Retry-After": str(retry_after)},
        )
    bucket.append(now)
    return RATE_LIMIT_MAX - len(bucket)


class SessionCreate(BaseModel):
    title: str = Field(default="New Chat", min_length=1, max_length=120)


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "task1-ai-chat"}


@app.get("/api/sessions")
def list_sessions(user_id: str = Depends(get_current_user)) -> list[dict]:
    with get_conn() as conn:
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
    return [dict(row) for row in rows]


@app.post("/api/sessions", status_code=status.HTTP_201_CREATED)
def create_session(payload: SessionCreate, user_id: str = Depends(get_current_user)) -> dict:
    session_id = str(uuid.uuid4())
    created_at = time.time()
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO sessions (id, user_id, title, created_at) VALUES (?, ?, ?, ?)",
            (session_id, user_id, payload.title.strip(), created_at),
        )
    return {
        "id": session_id,
        "title": payload.title.strip(),
        "created_at": created_at,
        "message_count": 0,
    }


@app.get("/api/sessions/{session_id}/messages")
def get_messages(session_id: str, user_id: str = Depends(get_current_user)) -> list[dict]:
    with get_conn() as conn:
        session = conn.execute(
            "SELECT id FROM sessions WHERE id = ? AND user_id = ?",
            (session_id, user_id),
        ).fetchone()
        if not session:
            raise HTTPException(status_code=404, detail="Session not found.")
        rows = conn.execute(
            """
            SELECT id, role, content, tokens, created_at
            FROM messages
            WHERE session_id = ?
            ORDER BY created_at ASC
            """,
            (session_id,),
        ).fetchall()
    return [dict(row) for row in rows]


@app.delete("/api/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_session(session_id: str, user_id: str = Depends(get_current_user)) -> None:
    with get_conn() as conn:
        session = conn.execute(
            "SELECT id FROM sessions WHERE id = ? AND user_id = ?",
            (session_id, user_id),
        ).fetchone()
        if not session:
            raise HTTPException(status_code=404, detail="Session not found.")
        conn.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
        conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))


async def _mock_stream(user_message: str) -> AsyncGenerator[str, None]:
    reply = (
        f"Thanks for your message about \"{user_message[:60]}\". "
        "This response is being streamed progressively token by token from the FastAPI "
        "Server-Sent Events (SSE) endpoint. You can switch sessions in the sidebar to reload "
        "previous conversation history, or test error and rate-limit handling directly in the UI."
    )
    for word in reply.split(" "):
        yield word + " "
        await asyncio.sleep(0.055)


@app.post("/api/sessions/{session_id}/chat/stream")
async def stream_chat(
    session_id: str,
    payload: ChatRequest,
    request: Request,
    user_id: str = Depends(get_current_user),
):
    remaining = enforce_rate_limit(user_id)

    with get_conn() as conn:
        session = conn.execute(
            "SELECT id, title FROM sessions WHERE id = ? AND user_id = ?",
            (session_id, user_id),
        ).fetchone()
        if not session:
            raise HTTPException(status_code=404, detail="Session not found.")

        # Auto-title new sessions from the first user prompt
        msg_count = conn.execute(
            "SELECT COUNT(*) FROM messages WHERE session_id = ?", (session_id,)
        ).fetchone()[0]
        if msg_count == 0 and session["title"] == "New Chat":
            new_title = payload.message.strip()[:40]
            conn.execute(
                "UPDATE sessions SET title = ? WHERE id = ?", (new_title, session_id)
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
            async for token in _mock_stream(payload.message):
                if await request.is_disconnected():
                    break
                chunks.append(token)
                yield f"data: {json.dumps({'type': 'token', 'content': token})}\n\n"
        except Exception as exc:
            yield f"data: {json.dumps({'type': 'error', 'detail': str(exc)})}\n\n"
            return

        full_text = "".join(chunks).strip()
        assistant_tokens = max(1, len(full_text.split()))
        with get_conn() as conn:
            conn.execute(
                "INSERT INTO messages (id, session_id, role, content, tokens, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (str(uuid.uuid4()), session_id, "assistant", full_text, assistant_tokens, time.time()),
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


@app.get("/api/usage")
def get_usage(user_id: str = Depends(get_current_user)) -> dict:
    with get_conn() as conn:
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
    return {
        "user_id": user_id,
        "total_sessions": row["total_sessions"],
        "total_messages": row["total_messages"],
        "total_tokens": row["total_tokens"],
        "estimated_cost_usd": round(row["total_tokens"] * 0.000002, 6),
    }


frontend_dir = BASE_DIR / "frontend"
if frontend_dir.exists():
    app.mount("/", StaticFiles(directory=str(frontend_dir), html=True), name="frontend")
