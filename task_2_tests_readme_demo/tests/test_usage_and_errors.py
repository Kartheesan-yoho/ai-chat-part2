"""Usage report and validation error tests."""

from __future__ import annotations


def test_usage_report_tracks_tokens_and_isolation(client, alice_headers, bob_headers):
    sid = client.post("/api/sessions", json={"title": "Usage"}, headers=alice_headers).json()["id"]
    client.post(
        f"/api/sessions/{sid}/chat/stream",
        json={"message": "Count my tokens please"},
        headers=alice_headers,
    )

    alice_usage = client.get("/api/usage", headers=alice_headers).json()
    bob_usage = client.get("/api/usage", headers=bob_headers).json()

    assert alice_usage["user_id"] == "alice"
    assert alice_usage["total_sessions"] == 1
    assert alice_usage["total_messages"] == 2
    assert alice_usage["total_tokens"] > 0
    assert alice_usage["estimated_cost_usd"] >= 0

    assert bob_usage["user_id"] == "bob"
    assert bob_usage["total_sessions"] == 0
    assert bob_usage["total_messages"] == 0
    assert bob_usage["total_tokens"] == 0


def test_empty_message_returns_422(client, alice_headers):
    sid = client.post("/api/sessions", json={"title": "Val"}, headers=alice_headers).json()["id"]
    res = client.post(
        f"/api/sessions/{sid}/chat/stream",
        json={"message": ""},
        headers=alice_headers,
    )
    assert res.status_code == 422


def test_nonexistent_session_returns_404(client, alice_headers):
    res = client.get("/api/sessions/does-not-exist/messages", headers=alice_headers)
    assert res.status_code == 404
