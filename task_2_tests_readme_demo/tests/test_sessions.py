"""Session lifecycle and cross-user isolation tests."""

from __future__ import annotations


def test_create_and_list_only_own_sessions(client, alice_headers, bob_headers):
    alice_res = client.post("/api/sessions", json={"title": "Alice Chat"}, headers=alice_headers)
    bob_res = client.post("/api/sessions", json={"title": "Bob Chat"}, headers=bob_headers)

    assert alice_res.status_code == 201
    assert bob_res.status_code == 201

    alice_sessions = client.get("/api/sessions", headers=alice_headers).json()
    bob_sessions = client.get("/api/sessions", headers=bob_headers).json()

    assert [s["title"] for s in alice_sessions] == ["Alice Chat"]
    assert [s["title"] for s in bob_sessions] == ["Bob Chat"]


def test_user_cannot_read_other_users_messages(client, alice_headers, bob_headers):
    session_id = client.post(
        "/api/sessions", json={"title": "Private"}, headers=alice_headers
    ).json()["id"]

    res = client.get(f"/api/sessions/{session_id}/messages", headers=bob_headers)
    assert res.status_code == 404


def test_user_cannot_stream_into_other_users_session(client, alice_headers, bob_headers):
    session_id = client.post(
        "/api/sessions", json={"title": "Private"}, headers=alice_headers
    ).json()["id"]

    res = client.post(
        f"/api/sessions/{session_id}/chat/stream",
        json={"message": "Sneaky prompt"},
        headers=bob_headers,
    )
    assert res.status_code == 404


def test_user_cannot_delete_other_users_session(client, alice_headers, bob_headers):
    session_id = client.post(
        "/api/sessions", json={"title": "Private"}, headers=alice_headers
    ).json()["id"]

    res = client.delete(f"/api/sessions/{session_id}", headers=bob_headers)
    assert res.status_code == 404

    # Alice still owns her session
    alice_sessions = client.get("/api/sessions", headers=alice_headers).json()
    assert len(alice_sessions) == 1


def test_owner_can_delete_session(client, alice_headers):
    session_id = client.post(
        "/api/sessions", json={"title": "Temp"}, headers=alice_headers
    ).json()["id"]

    del_res = client.delete(f"/api/sessions/{session_id}", headers=alice_headers)
    assert del_res.status_code == 204
    assert client.get("/api/sessions", headers=alice_headers).json() == []
