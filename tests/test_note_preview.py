def test_note_preview(client, notes_dir):
    text = "Grüße\n"
    (notes_dir / "my note.txt").write_text(text, encoding="utf-8")
    (notes_dir / "alias.txt").symlink_to(notes_dir / "my note.txt")
    (notes_dir / "too-big.md").write_bytes(b"x" * (512 * 1024 + 1))

    response = client.get("/api/notes/my%20note.txt")
    assert response.status_code == 200
    assert response.json() == {"filename": "my note.txt", "text": text}
    assert client.get("/api/notes/..%2Fsecret.md").status_code == 400
    assert client.get("/api/notes/missing.md").status_code == 404
    assert client.get("/api/notes/alias.txt").status_code == 404
    assert client.get("/api/notes/too-big.md").status_code == 400
