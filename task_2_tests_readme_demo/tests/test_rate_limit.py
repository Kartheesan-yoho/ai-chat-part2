"""Sliding-window rate limiting tests."""

from __future__ import annotations

import pytest
from fastapi import HTTPException

from app import main
from app.rate_limiter import SlidingWindowRateLimiter


def test_rate_limiter_unit_window_reset():
    limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=10)

    assert limiter.check("alice", now=100.0) == 1
    assert limiter.check("alice", now=101.0) == 0

    with pytest.raises(HTTPException) as exc:
        limiter.check("alice", now=102.0)
    assert exc.value.status_code == 429
    assert "Retry-After" in exc.value.headers

    # Different user is unaffected
    assert limiter.check("bob", now=102.0) == 1

    # Window expires for alice
    assert limiter.check("alice", now=111.0) == 1


def test_stream_endpoint_enforces_rate_limit(client, alice_headers, bob_headers):
    main.rate_limiter.max_requests = 2
    main.rate_limiter.window_seconds = 60
    main.rate_limiter.reset()

    alice_sid = client.post("/api/sessions", json={"title": "RL"}, headers=alice_headers).json()["id"]
    bob_sid = client.post("/api/sessions", json={"title": "Bob"}, headers=bob_headers).json()["id"]

    for i in range(2):
        res = client.post(
            f"/api/sessions/{alice_sid}/chat/stream",
            json={"message": f"msg {i}"},
            headers=alice_headers,
        )
        assert res.status_code == 200

    blocked = client.post(
        f"/api/sessions/{alice_sid}/chat/stream",
        json={"message": "over limit"},
        headers=alice_headers,
    )
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers

    # Bob is not blocked by Alice's rate limit
    bob_res = client.post(
        f"/api/sessions/{bob_sid}/chat/stream",
        json={"message": "hello"},
        headers=bob_headers,
    )
    assert bob_res.status_code == 200
