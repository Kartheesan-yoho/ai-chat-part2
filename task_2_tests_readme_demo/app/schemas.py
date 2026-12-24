"""Pydantic request and response schemas."""

from __future__ import annotations

from pydantic import BaseModel, Field


class SessionCreate(BaseModel):
    title: str = Field(default="New Chat", min_length=1, max_length=120)


class SessionOut(BaseModel):
    id: str
    title: str
    created_at: float
    message_count: int = 0


class MessageOut(BaseModel):
    id: str
    role: str
    content: str
    tokens: int
    created_at: float


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)


class UsageOut(BaseModel):
    user_id: str
    total_sessions: int
    total_messages: int
    total_tokens: int
    estimated_cost_usd: float
