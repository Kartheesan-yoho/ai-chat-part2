"""Mocked SSE streaming reply and persistence tests."""

from __future__ import annotations

import json

from app import main


def _parse_sse_events(body: str) -> list[dict]:
    events = []
    for line in body.splitlines():
        line = line.strip()
        if line.startswith("data:"):
            events.append(json.loads(line[5:].strip()))
    return events


def test_mocked_streaming_reply_and_history_reload(client, alice_headers, monkeypatch):
    async def fake_llm_stream(prompt: str, history: list[dict]):
        assert prompt == "Explain SSE"
        assert history == []
        for chunk in ["Hello ", "from ", "mocked ", "stream!"]:
            yield chunk

    monkeypatch.setattr(main, "stream_llm_reply", fake_llm_stream)

    session_id = client.post(
        "/api/sessions", json={"title": "New Chat"}, headers=alice_headers
    ).json()["id"]

    res = client.post(
        f"/api/sessions/{session_id}/chat/stream",
        json={"message": "Explain SSE"},
        headers=alice_headers,
    )
    assert res.status_code == 200
    assert "text/event-stream" in res.headers["content-type"]
    assert res.headers["X-RateLimit-Remaining"] == "4"

    events = _parse_sse_events(res.text)
    tokens = [e["content"] for e in events if e["type"] == "token"]
    done_events = [e for e in events if e["type"] == "done"]

    assert "".join(tokens) == "Hello from mocked stream!"
    assert len(done_events) == 1

    # Verify history reload persists both user and assistant messages
    messages = client.get(
        f"/api/sessions/{session_id}/messages", headers=alice_headers
    ).json()
    assert len(messages) == 2
    assert messages[0]["role"] == "user"
    assert messages[0]["content"] == "Explain SSE"
    assert messages[1]["role"] == "assistant"
    assert messages[1]["content"] == "Hello from mocked stream!"


def test_default_llm_stream_works(client, alice_headers):
    session_id = client.post(
        "/api/sessions", json={"title": "Default"}, headers=alice_headers
    ).json()["id"]

    res = client.post(
        f"/api/sessions/{session_id}/chat/stream",
        json={"message": "Hi there"},
        headers=alice_headers,
    )
    assert res.status_code == 200
    events = _parse_sse_events(res.text)
    assert any(e["type"] == "token" for e in events)
    assert events[-1]["type"] == "done"


def test_stream_handles_llm_error_gracefully(client, alice_headers, monkeypatch):
    async def failing_stream(prompt: str, history: list[dict]):
        yield "partial "
        raise RuntimeError("LLM provider timeout")

    monkeypatch.setattr(main, "stream_llm_reply", failing_stream)

    session_id = client.post(
        "/api/sessions", json={"title": "Err"}, headers=alice_headers
    ).json()["id"]

    res = client.post(
        f"/api/sessions/{session_id}/chat/stream",
        json={"message": "Trigger error"},
        headers=alice_headers,
    )
    assert res.status_code == 200
    events = _parse_sse_events(res.text)
    error_events = [e for e in events if e["type"] == "error"]
    assert len(error_events) == 1
    assert "LLM provider timeout" in error_events[0]["detail"]
