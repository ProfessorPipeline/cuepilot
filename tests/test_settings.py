"""Settings persistence and validation (API_CONTRACT: Settings)."""

import json


def test_defaults(client):
    body = client.get("/api/settings").json()

    assert body["answer_size"] == "balanced"
    assert body["answer_style"] == "bullets"
    assert body["auto_answer"] is False
    assert 1 <= body["rolling_transcript_lines"] <= 100


def test_partial_put_returns_full_object(client):
    response = client.put("/api/settings", json={"answer_size": "concise"})

    assert response.status_code == 200
    body = response.json()
    assert body["answer_size"] == "concise"
    assert body["answer_style"] == "bullets"
    assert body["auto_answer"] is False


def test_full_put_persists_across_requests(client):
    payload = {
        "answer_size": "detailed",
        "answer_style": "star",
        "auto_answer": True,
        "rolling_transcript_lines": 40,
    }
    assert client.put("/api/settings", json=payload).status_code == 200

    body = client.get("/api/settings").json()
    assert {k: body[k] for k in payload} == payload


def test_settings_written_to_data_dir(client, data_dir):
    client.put("/api/settings", json={"answer_style": "spoken"})

    stored = json.loads((data_dir / "settings.json").read_text(encoding="utf-8"))
    assert stored["answer_style"] == "spoken"


def test_settings_survive_reading_from_disk(client, data_dir):
    client.put("/api/settings", json={"answer_size": "detailed"})

    raw = json.loads((data_dir / "settings.json").read_text(encoding="utf-8"))
    assert raw["answer_size"] == "detailed"


def test_all_valid_enum_values_accepted(client):
    for size in ("concise", "balanced", "detailed"):
        assert client.put("/api/settings", json={"answer_size": size}).status_code == 200
    for style in ("bullets", "spoken", "star", "custom_strict"):
        assert client.put("/api/settings", json={"answer_style": style}).status_code == 200


def test_invalid_answer_size_422(client):
    assert client.put("/api/settings", json={"answer_size": "huge"}).status_code == 422


def test_invalid_answer_style_422(client):
    assert client.put("/api/settings", json={"answer_style": "poem"}).status_code == 422


def test_rolling_lines_bounds_422(client):
    assert client.put("/api/settings", json={"rolling_transcript_lines": 0}).status_code == 422
    assert client.put("/api/settings", json={"rolling_transcript_lines": 101}).status_code == 422


def test_rolling_lines_bounds_accepted(client):
    assert client.put("/api/settings", json={"rolling_transcript_lines": 1}).status_code == 200
    assert client.put("/api/settings", json={"rolling_transcript_lines": 100}).status_code == 200


def test_auto_answer_must_be_bool(client):
    assert client.put("/api/settings", json={"auto_answer": "maybe"}).status_code == 422


def test_settings_changed_broadcast_on_put(client):
    with client.websocket_connect("/ws/prompter") as ws:
        client.put("/api/settings", json={"answer_size": "concise"})
        message = ws.receive_json()

    assert message["type"] == "settings_changed"
    assert message["settings"]["answer_size"] == "concise"
    assert "active_preset_id" in message
