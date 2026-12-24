"""Bonus Challenge backend: supports mid-stream cancellation via both
client disconnect (AbortController) and an explicit /stop endpoint.
"""

from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import time
import uuid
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
DB_PATH = os.getenv("DATABASE_URL", f"sqlite:///{BASE_DIR / 'bonus_chat.db'}").replace(
    "sqlite:///", ""
)
STREAM_DELAY = float(os.getenv("LLM_STREAM_DELAY_SECONDS", "0.09"))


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
        "http://localhost:8000,http://127.0.0.1:8000,http://localhost:3000,http://127.0.0.1:3000",
    )
    return [o.strip() for o in raw.split(",") if o.strip()]


API_KEYS = _parse_api_keys()
# Active cancellation flags keyed by (user_id, session_id)
active_stop_events: dict[tuple[str, str], asyncio.Event] = {}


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
                stopped INTEGER NOT NULL DEFAULT 0,
                created_at REAL NOT NULL,
                FOREIGN KEY (session_id) REFERENCES sessions (id) ON DELETE CASCADE
            );
            """
        )


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title="Bonus - AI Chat with Stop Generating", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_parse_cors_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-API-Key"],
)


def get_current_user(x_api_key: str | None = Header(default=None, alias="X-API-Key")) -> str:
    if not x_api_key or x_api_key not in API_KEYS:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid X-API-Key header.",
        )
    return API_KEYS[x_api_key]


class SessionCreate(BaseModel):
    title: str = Field(default="New Chat", min_length=1, max_length=120)


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "feature": "stop-generating"}


@app.get("/api/sessions")
def list_sessions(user_id: str = Depends(get_current_user)) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT s.id, s.title, s.created_at, COUNT(m.id) AS message_count
            FROM sessions s
            LEFT JOIN messages m ON m.session_id = s.id
            WHERE s.user_id = ?
            GROUP BY s.id
            ORDER BY s.created_at DESC
            """,
            (user_id,),
        ).fetchall()
    return [dict(r) for r in rows]


@app.post("/api/sessions", status_code=status.HTTP_201_CREATED)
def create_session(payload: SessionCreate, user_id: str = Depends(get_current_user)) -> dict:
    session_id = str(uuid.uuid4())
    created_at = time.time()
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO sessions (id, user_id, title, created_at) VALUES (?, ?, ?, ?)",
            (session_id, user_id, payload.title.strip(), created_at),
        )
    return {"id": session_id, "title": payload.title.strip(), "created_at": created_at, "message_count": 0}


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
            "SELECT id, role, content, stopped, created_at FROM messages "
            "WHERE session_id = ? ORDER BY created_at ASC",
            (session_id,),
        ).fetchall()
    return [
        {**dict(r), "stopped": bool(r["stopped"])}
        for r in rows
    ]


@app.post("/api/sessions/{session_id}/stop")
def stop_generation(session_id: str, user_id: str = Depends(get_current_user)) -> dict:
    key = (user_id, session_id)
    stop_event = active_stop_events.get(key)
    if not stop_event:
        return {"status": "no_active_stream", "session_id": session_id}
    stop_event.set()
    return {"status": "stopping", "session_id": session_id}


async def _long_stream_reply(prompt: str) -> AsyncGenerator[str, None]:
    reply = (
        f"Here is a longer streamed explanation for '{prompt[:50]}' designed so you have "
        "plenty of time to click the Stop Generating button mid-response. "
        "When you click Stop Generating, the frontend immediately aborts the fetch stream "
        "with AbortController and also notifies the server stop endpoint so the backend "
        "stops producing tokens immediately, saves the partial reply marked as stopped, "
        "and avoids wasting additional LLM tokens or cost. "
        "You can then reload the session at any time and still see the exact partial answer "
        "that was generated before cancellation."
    )
    for word in reply.split(" "):
        yield word + " "
        await asyncio.sleep(STREAM_DELAY)


@app.post("/api/sessions/{session_id}/chat/stream")
async def stream_chat(
    session_id: str,
    payload: ChatRequest,
    request: Request,
    user_id: str = Depends(get_current_user),
):
    with get_conn() as conn:
        session = conn.execute(
            "SELECT id, title FROM sessions WHERE id = ? AND user_id = ?",
            (session_id, user_id),
        ).fetchone()
        if not session:
            raise HTTPException(status_code=404, detail="Session not found.")
        conn.execute(
            "INSERT INTO messages (id, session_id, role, content, stopped, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (str(uuid.uuid4()), session_id, "user", payload.message, 0, time.time()),
        )

    stop_event = asyncio.Event()
    key = (user_id, session_id)
    active_stop_events[key] = stop_event

    async def event_generator() -> AsyncGenerator[str, None]:
        chunks: list[str] = []
        stopped = False
        try:
            async for chunk in _long_stream_reply(payload.message):
                if stop_event.is_set() or await request.is_disconnected():
                    stopped = True
                    break
                chunks.append(chunk)
                yield f"data: {json.dumps({'type': 'token', 'content': chunk})}\n\n"
        finally:
            active_stop_events.pop(key, None)
            partial = "".join(chunks).strip()
            if partial:
                with get_conn() as conn:
                    conn.execute(
                        "INSERT INTO messages (id, session_id, role, content, stopped, created_at) "
                        "VALUES (?, ?, ?, ?, ?, ?)",
                        (str(uuid.uuid4()), session_id, "assistant", partial, int(stopped), time.time()),
                    )

        event_type = "stopped" if stopped else "done"
        yield f"data: {json.dumps({'type': event_type, 'stopped': stopped})}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
    )


frontend_dir = BASE_DIR / "frontend"
if frontend_dir.exists():
    app.mount("/", StaticFiles(directory=str(frontend_dir), html=True), name="frontend")
