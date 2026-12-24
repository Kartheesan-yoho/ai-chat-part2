"""LLM streaming provider (supports mocked streaming in tests & local demos)."""

from __future__ import annotations

import asyncio
from typing import AsyncGenerator

from .config import settings


async def stream_llm_reply(
    prompt: str,
    history: list[dict],
) -> AsyncGenerator[str, None]:
    """Yield response chunks progressively.

    In production, replace or branch to the configured OpenAI/LLM SDK stream.
    """
    turn_count = len(history)
    reply = (
        f"Here is a streamed reply to '{prompt[:60]}' "
        f"(context messages: {turn_count}). "
        "Each token is emitted over Server-Sent Events and saved to SQLite when complete."
    )
    for word in reply.split(" "):
        yield word + " "
        if settings.llm_stream_delay_seconds > 0:
            await asyncio.sleep(settings.llm_stream_delay_seconds)
