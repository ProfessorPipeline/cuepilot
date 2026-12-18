"""Shared pytest fixtures for CuePilot."""

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def notes_dir(tmp_path, monkeypatch):
    """Point NOTES_DIR at an isolated temp directory with two notes files."""
    (tmp_path / "a.md").write_text("# Alpha\npoint one", encoding="utf-8")
    (tmp_path / "b.md").write_text("# Beta\npoint two", encoding="utf-8")
    monkeypatch.setenv("NOTES_DIR", str(tmp_path))
    return tmp_path


@pytest.fixture
def client(notes_dir, monkeypatch):
    """TestClient with the app lifespan running against the temp notes dir.

    server.security.PrivateAccess rejects non-loopback peers unless a bearer
    token is configured, so the test sets a token and sends it as the
    documented Authorization header (no access-control bypass).
    """
    monkeypatch.setenv("CUEPILOT_ACCESS_TOKEN", "test-token")
    from server.main import app

    headers = {"Authorization": "Bearer test-token"}
    with TestClient(app, headers=headers) as test_client:
        yield test_client
