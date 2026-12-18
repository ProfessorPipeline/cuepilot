"""Shared pytest fixtures for CuePilot.

Every test runs against temp directories: CUEPILOT_DATA_DIR (presets, notes
state, settings) and NOTES_DIR (notes). The real data/ and notes/ folders are
never touched.
"""

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def _isolate_data_dir(tmp_path, monkeypatch):
    """Default every test to an isolated, empty data directory."""
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setenv("CUEPILOT_DATA_DIR", str(data))
    return data


@pytest.fixture
def data_dir(_isolate_data_dir):
    return _isolate_data_dir


@pytest.fixture
def notes_dir(tmp_path, monkeypatch):
    """Point NOTES_DIR at an isolated temp directory with two notes files."""
    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "a.md").write_text("# Alpha\npoint one", encoding="utf-8")
    (notes / "b.md").write_text("# Beta\npoint two", encoding="utf-8")
    monkeypatch.setenv("NOTES_DIR", str(notes))
    return notes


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
