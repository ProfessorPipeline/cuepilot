"""PCM normalization, batching and native lifecycle without a model download."""
import struct

import pytest

from server.stt import StreamingTranscriber, TranscriptEvent


class Native:
    def __init__(self):
        self.batches = []
        self.stops = self.closes = 0

    def add_audio(self, samples, sample_rate):
        assert sample_rate == 16000
        self.batches.append(samples)

    def stop(self):
        self.stops += 1

    def close(self):
        self.closes += 1


def test_pcm_normalization_large_and_small_frames():
    stream = StreamingTranscriber()
    native = stream._native = Native()
    values = [-32768, -1, 0, 1, 32767] * 10000
    pcm = struct.pack('<' + 'h' * len(values), *values)
    assert stream.feed(b'') == []
    assert stream.feed(pcm[:2]) == []
    assert stream.feed(pcm[2:]) == []
    assert all(len(batch) <= 16000 for batch in native.batches)
    assert [sample for batch in native.batches for sample in batch] == [value / 32768 for value in values]
    with pytest.raises(RuntimeError, match='complete 2-byte'):
        stream.feed(b'Z')
    stream.feed(b'\x00\x00')  # invalid frame did not poison the stream
    stream._events.append(TranscriptEvent('final test', True))
    assert stream.close() == [TranscriptEvent('final test', True)]
    assert stream.close() == []
    assert native.stops == native.closes == 1
    with pytest.raises(RuntimeError, match='closed'):
        stream.feed(b'\x00\x00')


def test_empty_stream_does_not_load_model(monkeypatch):
    stream = StreamingTranscriber()
    monkeypatch.setattr(stream, '_load', lambda: pytest.fail('unnecessary model load'))
    assert stream.feed(b'') == []
    assert stream.close() == []
