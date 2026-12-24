"""Authentication tests: missing, invalid, and valid API keys."""

from __future__ import annotations


def test_health_is_public(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


def test_missing_api_key_returns_401(client):
    res = client.get("/api/sessions")
    assert res.status_code == 401
    assert "Missing" in res.json()["detail"]


def test_invalid_api_key_returns_401(client):
    res = client.get("/api/sessions", headers={"X-API-Key": "wrong-key"})
    assert res.status_code == 401
    assert "Invalid" in res.json()["detail"]


def test_valid_api_key_allows_access(client, alice_headers):
    res = client.get("/api/sessions", headers=alice_headers)
    assert res.status_code == 200
    assert res.json() == []
