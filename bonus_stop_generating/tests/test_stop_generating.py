"""Tests for the Bonus 'Stop generating' endpoint and cancellation behavior."""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient

from app import main


def test_stop_endpoint_when_no_active_stream(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DB_PATH", str(tmp_path / "bonus.db"))
    monkeypatch.setattr(main, "API_KEYS", {"alice-key": "alice"})
    main.init_db()

    with TestClient(main.app) as client:
        sid = client.post(
            "/api/sessions",
            json={"title": "Bonus"},
            headers={"X-API-Key": "alice-key"},
        ).json()["id"]

        res = client.post(
            f"/api/sessions/{sid}/stop",
            headers={"X-API-Key": "alice-key"},
        )
        assert res.status_code == 200
        assert res.json()["status"] == "no_active_stream"


def test_stop_endpoint_sets_active_stop_event(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DB_PATH", str(tmp_path / "bonus.db"))
    monkeypatch.setattr(main, "API_KEYS", {"alice-key": "alice"})
    main.init_db()

    ev = asyncio.Event()
    main.active_stop_events[("alice", "s1")] = ev
    try:
        with TestClient(main.app) as client:
            res = client.post(
                "/api/sessions/s1/stop",
                headers={"X-API-Key": "alice-key"},
            )
            assert res.status_code == 200
            assert res.json()["status"] == "stopping"
            assert ev.is_set() is True
    finally:
        main.active_stop_events.pop(("alice", "s1"), None)
