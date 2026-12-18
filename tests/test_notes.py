"""Notes upload/list/PATCH/DELETE (API_CONTRACT: Notes).

Uses only temp directories via the notes_dir fixture; never touches notes/.
"""

import io
import json

import pytest

EXAMPLE = "example_presentation.md"


@pytest.fixture
def example_note(notes_dir):
    (notes_dir / EXAMPLE).write_text("# Example\nsample", encoding="utf-8")
    return notes_dir / EXAMPLE


def test_list_returns_md_and_txt_only(client, notes_dir):
    (notes_dir / "c.txt").write_text("plain", encoding="utf-8")
    (notes_dir / "skip.pdf").write_bytes(b"%PDF")

    notes = client.get("/api/notes").json()["notes"]
    names = {n["filename"] for n in notes}

    assert {"a.md", "b.md", "c.txt"} <= names
    assert "skip.pdf" not in names


def test_list_excludes_symlinks(client, notes_dir, tmp_path):
    secret = tmp_path / "secret.md"
    secret.write_text("private", encoding="utf-8")
    (notes_dir / "leak.md").symlink_to(secret)

    names = {n["filename"] for n in client.get("/api/notes").json()["notes"]}

    assert "leak.md" not in names


def test_list_note_shape_and_defaults(client):
    notes = client.get("/api/notes").json()["notes"]
    a = next(n for n in notes if n["filename"] == "a.md")

    assert set(a) >= {"filename", "size", "chars", "enabled", "example"}
    assert a["enabled"] is True
    assert a["example"] is False
    assert a["chars"] == len("# Alpha\npoint one")


def test_example_file_is_flagged(client, example_note):
    notes = client.get("/api/notes").json()["notes"]
    example = next(n for n in notes if n["filename"] == EXAMPLE)

    assert example["example"] is True


def test_upload_multipart_creates_note(client, notes_dir):
    response = client.post(
        "/api/notes/upload",
        files={"file": ("new-note.md", io.BytesIO(b"# New"), "text/markdown")},
    )

    assert response.status_code == 201
    assert response.json()["filename"] == "new-note.md"
    assert (notes_dir / "new-note.md").read_text(encoding="utf-8") == "# New"


def test_upload_json_creates_txt_note(client, notes_dir):
    response = client.post(
        "/api/notes/upload", json={"filename": "memo.txt", "text": "hello"}
    )

    assert response.status_code == 201
    assert (notes_dir / "memo.txt").read_text(encoding="utf-8") == "hello"


def test_upload_triggers_reload_count(client):
    client.post("/api/notes/upload", json={"filename": "x.md", "text": "x"})

    with client.websocket_connect("/ws/prompter") as ws:
        ws.send_json({"type": "reload_notes"})
        assert ws.receive_json() == {"type": "notes_reloaded", "count": 3}


def test_upload_sanitizes_filename_to_basename(client, notes_dir):
    response = client.post(
        "/api/notes/upload", json={"filename": "my notes (v2).md", "text": "t"}
    )

    assert response.status_code == 201
    assert "(" not in response.json()["filename"]
    assert response.json()["filename"].endswith(".md")


@pytest.mark.parametrize(
    "filename",
    ["../escape.md", "..\\escape.md", "sub/../../escape.md", "/etc/x.md", "..", "../../../../tmp/x.md"],
)
def test_path_traversal_rejected(client, notes_dir, tmp_path, filename):
    response = client.post("/api/notes/upload", json={"filename": filename, "text": "x"})

    assert response.status_code == 400
    assert not (tmp_path / "escape.md").exists()
    assert not (notes_dir.parent / "x.md").exists()


@pytest.mark.parametrize("filename", ["evil.py", "noext", "bin.exe", "x.md.sh"])
def test_bad_extension_rejected(client, filename):
    response = client.post("/api/notes/upload", json={"filename": filename, "text": "x"})

    assert response.status_code == 400


def test_oversize_upload_rejected(client):
    response = client.post(
        "/api/notes/upload",
        json={"filename": "big.md", "text": "a" * (512 * 1024 + 1)},
    )

    assert response.status_code in (400, 413, 422)


def test_upload_cannot_overwrite_example(client, example_note):
    response = client.post(
        "/api/notes/upload", json={"filename": EXAMPLE, "text": "pwned"}
    )

    assert response.status_code in (400, 403, 409)
    assert example_note.read_text(encoding="utf-8") == "# Example\nsample"


def test_patch_disables_and_reenables_note(client, notes_dir, data_dir):
    response = client.patch("/api/notes/a.md", json={"enabled": False})

    assert response.status_code == 200
    assert response.json()["enabled"] is False
    assert any(n["filename"] == "a.md" and n["enabled"] is False
               for n in client.get("/api/notes").json()["notes"])

    assert client.patch("/api/notes/a.md", json={"enabled": True}).json()["enabled"] is True


def test_patch_persists_to_notes_state(client, data_dir):
    client.patch("/api/notes/b.md", json={"enabled": False})

    state = json.loads((data_dir / "notes_state.json").read_text(encoding="utf-8"))
    assert "b.md" in json.dumps(state)


def test_patch_unknown_note_404(client):
    assert client.patch("/api/notes/missing.md", json={"enabled": False}).status_code == 404


def test_patch_traversal_rejected(client):
    response = client.patch("/api/notes/..%2Fsecret.md", json={"enabled": False})

    assert response.status_code in (400, 404)


def test_reload_counts_only_enabled_notes(client):
    client.patch("/api/notes/a.md", json={"enabled": False})

    with client.websocket_connect("/ws/prompter") as ws:
        ws.send_json({"type": "reload_notes"})
        assert ws.receive_json() == {"type": "notes_reloaded", "count": 1}


def test_delete_removes_file_and_returns_204(client, notes_dir):
    assert client.delete("/api/notes/a.md").status_code == 204
    assert not (notes_dir / "a.md").exists()


def test_delete_example_forbidden(client, example_note):
    assert client.delete(f"/api/notes/{EXAMPLE}").status_code == 403
    assert example_note.exists()


def test_delete_unknown_404(client):
    assert client.delete("/api/notes/nope.md").status_code == 404


def test_delete_traversal_rejected(client, tmp_path):
    victim = tmp_path / "victim.md"
    victim.write_text("keep", encoding="utf-8")

    response = client.delete("/api/notes/..%2Fvictim.md")

    assert response.status_code in (400, 404)
    assert victim.exists()
