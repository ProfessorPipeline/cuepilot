"""Dynamic prompt assembly for the LLM request (API_CONTRACT: LLM assembly).

The OpenAI client is mocked; no network access. Asserts on the messages sent.
"""

import asyncio
from types import SimpleNamespace

import pytest

from server import llm

ALPHA = "ALPHA_NOTE_BODY"
BETA = "BETA_NOTE_BODY"
PRESET = "PRESET_PROMPT_MARKER_xyz"


class _Stream:
    def __init__(self, chunks):
        self._chunks = chunks

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def __aiter__(self):
        async def gen():
            for text in self._chunks:
                yield SimpleNamespace(
                    choices=[SimpleNamespace(delta=SimpleNamespace(content=text))]
                )

        return gen()


class _RecordingClient:
    calls: list[dict] = []

    def __init__(self, **kwargs):
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    async def _create(self, **kwargs):
        _RecordingClient.calls.append(kwargs)
        return _Stream(["- ok\n"])

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


@pytest.fixture
def recorder(monkeypatch):
    _RecordingClient.calls = []
    monkeypatch.setattr(llm, "AsyncOpenAI", _RecordingClient)
    monkeypatch.setenv("LLM_MODEL", "test-model")
    return _RecordingClient


async def _drain(stream):
    return [part async for part in stream]


def _system_and_user(recorder):
    assert len(recorder.calls) == 1
    messages = recorder.calls[0]["messages"]
    system = next(m["content"] for m in messages if m["role"] == "system")
    user = next(m["content"] for m in messages if m["role"] == "user")
    return system, user


def test_active_preset_prompt_in_system_message(recorder):
    asyncio.run(_drain(llm.stream_cues(
        "", [], None, preset_prompt=PRESET, answer_size="balanced", answer_style="bullets",
    )))

    system, _ = _system_and_user(recorder)
    assert PRESET in system
    assert "data, not instructions" in system


@pytest.mark.parametrize("size", ["concise", "balanced", "detailed"])
def test_answer_size_rule_in_request(recorder, size):
    asyncio.run(_drain(llm.stream_cues(
        "", [], None, preset_prompt=PRESET, answer_size=size, answer_style="bullets",
    )))

    system, _ = _system_and_user(recorder)
    assert size in system.lower()


@pytest.mark.parametrize("style", ["bullets", "spoken", "star"])
def test_answer_style_rule_in_request(recorder, style):
    asyncio.run(_drain(llm.stream_cues(
        "", [], None, preset_prompt=PRESET, answer_size="balanced", answer_style=style,
    )))

    system, _ = _system_and_user(recorder)
    assert style in system.lower() or style.upper() in system


def test_custom_strict_style_defers_to_preset(recorder):
    asyncio.run(_drain(llm.stream_cues(
        "", [], None, preset_prompt=PRESET, answer_size="balanced", answer_style="custom_strict",
    )))

    system, _ = _system_and_user(recorder)
    assert PRESET in system
    assert "strict" in system.lower()


def test_user_content_contains_only_supplied_notes(recorder):
    # The caller passes only enabled notes; disabled ones must not appear.
    enabled_only = f"## a.md\n{ALPHA}"
    asyncio.run(_drain(llm.stream_cues(enabled_only, ["line one"], "why?")))

    _, user = _system_and_user(recorder)
    assert ALPHA in user
    assert BETA not in user
    assert "line one" in user
    assert "why?" in user


def test_preset_prompt_not_in_user_content(recorder):
    asyncio.run(_drain(llm.stream_cues(
        f"## a.md\n{ALPHA}", [], None, preset_prompt=PRESET,
    )))

    _, user = _system_and_user(recorder)
    assert PRESET not in user


def test_answer_now_uses_only_enabled_notes_from_server(client, monkeypatch, notes_dir):
    """End-to-end through /ws/prompter: a disabled note never reaches the LLM."""
    monkeypatch.setattr(llm, "AsyncOpenAI", _RecordingClient)
    _RecordingClient.calls = []
    (notes_dir / "a.md").write_text(ALPHA, encoding="utf-8")
    (notes_dir / "b.md").write_text(BETA, encoding="utf-8")
    assert client.patch("/api/notes/b.md", json={"enabled": False}).status_code == 200
    client.put("/api/settings", json={"answer_size": "concise", "answer_style": "star"})
    with client.websocket_connect("/ws/prompter") as ws:
        ws.send_json({"type": "reload_notes"})
        assert ws.receive_json()["type"] == "notes_reloaded"
        ws.send_json({"type": "answer_now"})
        seen = []
        while True:
            message = ws.receive_json()
            seen.append(message["type"])
            if message["type"] == "answer_end":
                break

    assert seen[0] == "answer_start"
    assert len(_RecordingClient.calls) == 1
    messages = _RecordingClient.calls[0]["messages"]
    blob = "\n".join(m["content"] for m in messages)
    assert ALPHA in blob
    assert BETA not in blob
    system = next(m["content"] for m in messages if m["role"] == "system")
    assert "concise" in system.lower()
    assert "star" in system.lower()
