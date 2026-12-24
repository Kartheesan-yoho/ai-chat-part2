"""Shared pytest fixtures for Task 2 test suite."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import database, main
from app.config import settings


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """Provide a TestClient backed by an isolated temporary SQLite database."""
    db_file = tmp_path / "test_chat.db"
    monkeypatch.setattr(settings, "database_path", str(db_file))
    monkeypatch.setattr(settings, "api_keys", {"alice-key": "alice", "bob-key": "bob"})
    monkeypatch.setattr(settings, "llm_stream_delay_seconds", 0.0)

    database.init_db(str(db_file))
    main.rate_limiter.max_requests = 5
    main.rate_limiter.window_seconds = 60
    main.rate_limiter.reset()

    with TestClient(main.app) as test_client:
        yield test_client


@pytest.fixture()
def alice_headers() -> dict[str, str]:
    return {"X-API-Key": "alice-key"}


@pytest.fixture()
def bob_headers() -> dict[str, str]:
    return {"X-API-Key": "bob-key"}
