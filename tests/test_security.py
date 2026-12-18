import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from server.main import app
from server.config import Settings, load_notes_snapshot


def test_remote_requires_token(monkeypatch):
    monkeypatch.delenv('CUEPILOT_ACCESS_TOKEN', raising=False)
    with TestClient(app) as client:
        assert client.get('/health').status_code == 403
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect('/ws/prompter'):
                pass


def test_origin_rejected_even_with_token(client):
    assert client.get('/health', headers={'Origin': 'https://evil.example'}).status_code == 403
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect('/ws/prompter', headers={'Origin': 'https://evil.example'}):
            pass


def test_symlink_notes_excluded(tmp_path):
    secret = tmp_path / 'private.txt'
    secret.write_text('private data')
    (tmp_path / 'leak.md').symlink_to(secret)
    assert load_notes_snapshot(Settings(notes_dir=tmp_path)) == ('', 0)
