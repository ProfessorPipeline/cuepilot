"""WebSocket /ws/prompter tests."""


def test_prompter_connects_and_accepts_commands(client):
    with client.websocket_connect("/ws/prompter") as ws:
        ws.send_json({"type": "clear"})
        assert ws.receive_json() == {"type": "cleared"}


def test_reload_notes_returns_count(client, notes_dir):
    (notes_dir / "c.md").write_text("# Gamma", encoding="utf-8")

    with client.websocket_connect("/ws/prompter") as ws:
        ws.send_json({"type": "reload_notes"})
        assert ws.receive_json() == {"type": "notes_reloaded", "count": 3}


def test_invalid_command_returns_error(client):
    with client.websocket_connect("/ws/prompter") as ws:
        ws.send_json({"type": "nope"})
        message = ws.receive_json()

    assert message["type"] == "error"
