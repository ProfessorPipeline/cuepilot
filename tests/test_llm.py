"""LLM client tests: a mocked unit test and an optional live smoke test."""

import asyncio
import os
from types import SimpleNamespace

import httpx
import pytest

from server import llm


async def _collect(stream):
    return [part async for part in stream]


class _FakeStream:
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


class _FakeClient:
    last_kwargs = None
    chunks = []

    def __init__(self, **kwargs):
        _FakeClient.last_kwargs = kwargs
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    async def _create(self, **kwargs):
        _FakeClient.last_kwargs_create = kwargs
        return _FakeStream(_FakeClient.chunks)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


def test_stream_cues_streams_mocked_llm(monkeypatch, notes_dir):
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setattr(llm, "AsyncOpenAI", _FakeClient)
    _FakeClient.chunks = ["- first cue\n", "- second cue"]

    out = asyncio.run(_collect(llm.stream_cues("notes text", ["hello"], "why?")))

    assert out == ["- first cue\n", "- second cue"]
    sent = _FakeClient.last_kwargs_create
    assert sent["model"] == "test-model"
    assert sent["stream"] is True
    user_content = sent["messages"][1]["content"]
    assert "notes text" in user_content
    assert "hello" in user_content
    assert "why?" in user_content


def test_stream_cues_reports_connection_error(monkeypatch, notes_dir):
    class _Boom(_FakeClient):
        async def _create(self, **kwargs):
            raise llm.APIConnectionError(request=httpx.Request("POST", "http://test"))

    monkeypatch.setattr(llm, "AsyncOpenAI", _Boom)

    out = asyncio.run(_collect(llm.stream_cues("", [])))

    assert out == ["- [LLM error: could not reach the model gateway]"]


@pytest.mark.live
@pytest.mark.skipif(
    os.getenv("CUEPILOT_LIVE_LLM") != "1",
    reason="live LLM smoke test; set CUEPILOT_LIVE_LLM=1 with a reachable LLM_BASE_URL",
)
def test_live_llm_smoke():
    out = "".join(asyncio.run(_collect(llm.stream_cues("", ["Say hello."], None))))

    assert out.strip(), "live LLM returned no text"
    assert "[LLM error" not in out, out
