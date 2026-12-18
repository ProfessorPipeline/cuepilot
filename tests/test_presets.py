"""Preset CRUD, activation, and validation (API_CONTRACT: Presets)."""

import json

VALID = {
    "name": "Interview",
    "role_tag": "interview",
    "mode": "custom",
    "prompt": "Answer as a senior engineer.",
    "settings": {"role": "SWE", "topic": "backend", "focus": "APIs"},
}


def _create(client, **overrides):
    body = {**VALID, **overrides}
    return client.post("/api/presets", json=body)


def test_list_seeds_one_generic_preset(client):
    response = client.get("/api/presets")

    assert response.status_code == 200
    body = response.json()
    assert len(body["presets"]) >= 1
    assert "active_preset_id" in body


def test_create_preset_returns_201_with_generated_id(client):
    response = _create(client)

    assert response.status_code == 201
    preset = response.json()
    assert preset["id"]
    assert preset["name"] == "Interview"
    assert preset["mode"] == "custom"
    assert preset["settings"] == VALID["settings"]


def test_created_preset_appears_in_list(client):
    created = _create(client).json()

    ids = [p["id"] for p in client.get("/api/presets").json()["presets"]]
    assert created["id"] in ids


def test_update_preset(client):
    created = _create(client).json()

    response = client.put(
        f"/api/presets/{created['id']}",
        json={**VALID, "name": "Renamed", "prompt": "New prompt"},
    )

    assert response.status_code == 200
    assert response.json()["name"] == "Renamed"
    assert response.json()["prompt"] == "New prompt"


def test_update_unknown_preset_404(client):
    response = client.put("/api/presets/does-not-exist", json=VALID)

    assert response.status_code == 404


def test_delete_preset_returns_204_and_removes_it(client):
    created = _create(client).json()

    assert client.delete(f"/api/presets/{created['id']}").status_code == 204
    ids = [p["id"] for p in client.get("/api/presets").json()["presets"]]
    assert created["id"] not in ids


def test_delete_unknown_preset_404(client):
    assert client.delete("/api/presets/does-not-exist").status_code == 404


def test_activate_sets_active_id(client):
    created = _create(client).json()

    response = client.post(f"/api/presets/{created['id']}/activate")

    assert response.status_code == 200
    assert response.json() == {"active_preset_id": created["id"]}
    assert client.get("/api/presets").json()["active_preset_id"] == created["id"]


def test_activate_unknown_preset_404(client):
    assert client.post("/api/presets/does-not-exist/activate").status_code == 404


def test_deleting_active_preset_clears_active_id(client):
    created = _create(client).json()
    client.post(f"/api/presets/{created['id']}/activate")

    assert client.delete(f"/api/presets/{created['id']}").status_code == 204

    assert client.get("/api/presets").json()["active_preset_id"] is None


def test_invalid_mode_rejected_422(client):
    assert _create(client, mode="extra").status_code == 422


def test_empty_name_rejected_422(client):
    assert _create(client, name="").status_code == 422


def test_prompt_over_20000_chars_rejected_422(client):
    assert _create(client, prompt="x" * 20001).status_code == 422


def test_prompt_at_20000_chars_accepted(client):
    assert _create(client, prompt="x" * 20000).status_code == 201


def test_presets_persist_to_data_dir(client, data_dir):
    created = _create(client).json()

    stored = json.loads((data_dir / "presets.json").read_text(encoding="utf-8"))
    stored_ids = [p["id"] for p in (stored["presets"] if isinstance(stored, dict) else stored)]
    assert created["id"] in stored_ids
