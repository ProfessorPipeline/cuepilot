"""Lazy Moonshine Voice streaming transcription for binary PCM input."""

from contextlib import suppress
from dataclasses import dataclass
from threading import Lock

from .config import Settings, get_settings

# Moonshine caches downloaded model files in a shared location. Prevent
# simultaneous first-use loads from trying to write the same files.
_model_load_lock = Lock()


@dataclass(frozen=True)
class TranscriptEvent:
    text: str
    is_final: bool


class StreamingTranscriber:
    """Owns one native stream; feed and close are serialized per instance."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings if settings is not None else get_settings()
        self._lock = Lock()
        self._native = None
        self._events: list[TranscriptEvent] = []
        self._closed = False

    def _load(self) -> None:
        if self.settings.stt_provider.lower() != "moonshine":
            raise RuntimeError("Unsupported STT_PROVIDER; set it to moonshine.")
        if self.settings.audio_sample_rate != 16000:
            raise RuntimeError("The audio websocket requires AUDIO_SAMPLE_RATE=16000.")
        try:
            from moonshine_voice import ModelArch, get_model_for_language
            from moonshine_voice.transcriber import LineCompleted, LineStarted, LineTextChanged, Transcriber
        except Exception as exc:
            raise RuntimeError(
                "Moonshine Voice is unavailable; install moonshine-voice for this platform."
            ) from exc

        def on_event(event) -> None:
            if isinstance(event, LineCompleted):
                final = True
            elif isinstance(event, (LineStarted, LineTextChanged)) and not event.line.is_complete:
                if isinstance(event, LineStarted) and event.line.has_text_changed:
                    return  # A LineTextChanged event follows this one.
                final = False
            else:
                return
            if text := event.line.text.strip():
                self._events.append(TranscriptEvent(text, final))

        native = None
        try:
            with _model_load_lock:
                language = self.settings.stt_language
                preferred_arch = ModelArch.TINY_STREAMING if language.lower() in {"en", "english"} else None
                model_path, model_arch = get_model_for_language(language, preferred_arch)
                native = Transcriber(model_path=model_path, model_arch=model_arch)
            native.add_listener(on_event)
            native.start()
            self._native = native
        except Exception as exc:
            if native is not None:
                with suppress(Exception):
                    native.close()
            raise RuntimeError(
                "Could not load the Moonshine model for STT_LANGUAGE; "
                "check the language, model cache, and download access."
            ) from exc

    def _drain(self) -> list[TranscriptEvent]:
        events, self._events = self._events, []
        return events

    def feed(self, pcm16_bytes: bytes) -> list[TranscriptEvent]:
        with self._lock:
            if self._closed:
                raise RuntimeError("The transcription stream is closed.")
            if len(pcm16_bytes) % 2:
                raise RuntimeError("PCM16 audio must contain complete 2-byte samples.")
            if not pcm16_bytes:
                return []
            try:
                import numpy as np
            except ImportError as exc:
                raise RuntimeError("NumPy is required to decode PCM16 audio.") from exc
            if self._native is None:
                self._load()
            try:
                # Bound conversion/native batches even when a client sends a large
                # WebSocket message. Process sequentially to preserve sample order.
                for offset in range(0, len(pcm16_bytes), 32000):
                    samples = np.frombuffer(pcm16_bytes[offset:offset + 32000], dtype="<i2").astype(np.float32)
                    samples /= 32768.0
                    self._native.add_audio(samples.tolist(), sample_rate=self.settings.audio_sample_rate)
            except Exception as exc:
                raise RuntimeError("Moonshine could not transcribe the audio stream.") from exc
            return self._drain()

    def close(self) -> list[TranscriptEvent]:
        """Finalize pending audio and release native resources, if loaded."""
        with self._lock:
            self._closed = True
            if self._native is not None:
                native, self._native = self._native, None
                with suppress(Exception):
                    native.stop()
                with suppress(Exception):
                    native.close()
            return self._drain()
