"""HTTP endpoint tests: /health, /, /favicon.ico."""


def test_health_reports_ok_and_notes_count(client):
    response = client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["stt_provider"] == "moonshine"
    assert body["notes_loaded"] == 2
    assert "llm_model" in body


def test_index_serves_web_ui(client):
    response = client.get("/")

    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]


def test_favicon_returns_204(client):
    response = client.get("/favicon.ico")

    assert response.status_code == 204
