"""Audio protocol tests use fake STT: no model download or private audio."""
import asyncio
import threading

import pytest
from starlette.websockets import WebSocketDisconnect

from server import main
from server.stt import TranscriptEvent


@pytest.fixture
def streams(monkeypatch):
    instances = []

    class FakeTranscriber:
        def __init__(self, settings):
            self.frames = []
            self.closed = threading.Event()
            instances.append(self)

        def feed(self, pcm):
            self.frames.append(pcm)
            if pcm == b'XX':
                raise RuntimeError('PRIVATE_PROVIDER_ERROR')
            return [TranscriptEvent('test transcript', True)]

        def close(self):
            self.closed.set()
            return []

    monkeypatch.setattr(main, 'StreamingTranscriber', FakeTranscriber)
    return instances


@pytest.mark.parametrize('source', [None, 'mic', 'system', 'mixed'])
def test_source_status(client, streams, source):
    path = '/ws/audio' + (f'?source={source}' if source else '')
    with client.websocket_connect(path) as ws:
        assert ws.receive_json() == {'type': 'status', 'source': source or 'mic'}
    assert streams[0].closed.wait(2)


def test_source_rejected_without_echo_or_stt(client, streams, caplog):
    with client.websocket_connect('/ws/audio?source=PRIVATE_INVALID_SOURCE') as ws:
        assert ws.receive_json() == {'type': 'error', 'message': 'Invalid audio source.'}
        with pytest.raises(WebSocketDisconnect) as error:
            ws.receive_json()
        assert error.value.code == 1008
    assert streams == []
    assert 'PRIVATE_INVALID_SOURCE' not in caplog.text


def test_continuous_frames_and_recovery(client, streams, caplog):
    frames = [b'', b'\x00\x80', b'\xff\x7f' * 100000] + [b'\x01\x00'] * 30
    with client.websocket_connect('/ws/prompter') as prompter:
        with client.websocket_connect('/ws/audio') as ws:
            assert ws.receive_json()['type'] == 'status'
            for bad in [b'Z', b'ZZZ', 'PRIVATE_TEXT_PAYLOAD']:
                if isinstance(bad, bytes):
                    ws.send_bytes(bad)
                else:
                    ws.send_text(bad)
                assert ws.receive_json() == {'type': 'error', 'message': 'Expected binary PCM16 frames.'}
            for frame in frames:
                ws.send_bytes(frame)
                assert prompter.receive_json() == {
                    'type': 'transcript', 'text': 'test transcript', 'final': True,
                }
    assert streams[0].frames == frames
    assert streams[0].closed.wait(2)
    assert 'PRIVATE_TEXT_PAYLOAD' not in caplog.text
    assert 'test transcript' not in caplog.text


def test_rapid_stop_and_reconnect(client, streams):
    for _ in range(15):
        with client.websocket_connect('/ws/audio?source=mixed') as ws:
            assert ws.receive_json() == {'type': 'status', 'source': 'mixed'}
        assert streams[-1].closed.wait(2)
    assert len(streams) == 15
    assert all(stream.frames == [] for stream in streams)


def test_stt_failure_is_sanitized_and_closed(client, streams, caplog, capsys):
    with client.websocket_connect('/ws/audio') as ws:
        ws.receive_json()
        ws.send_bytes(b'XX')
        assert ws.receive_json() == {
            'type': 'error',
            'message': 'Speech recognition failed. Check the local STT configuration.',
        }
        with pytest.raises(WebSocketDisconnect) as error:
            ws.receive_json()
        assert error.value.code == 1011
    assert streams[0].closed.wait(2)
    captured = capsys.readouterr()
    assert 'PRIVATE_PROVIDER_ERROR' not in caplog.text + captured.out + captured.err


@pytest.mark.parametrize('failure', [OSError, WebSocketDisconnect])
def test_abrupt_disconnect_releases_stream(client, streams, failure):
    class BrokenSocket:
        query_params = {'source': 'system'}

        async def accept(self):
            pass

        async def send_json(self, message):
            pass

        async def receive(self):
            raise failure()

    asyncio.run(main.audio(BrokenSocket()))
    assert streams[0].closed.is_set()


def test_audio_still_enforces_private_access(client, streams):
    with pytest.raises(WebSocketDisconnect) as error:
        with client.websocket_connect('/ws/audio', headers={'Origin': 'https://evil.example'}):
            pass
    assert error.value.code == 1008
    assert streams == []
