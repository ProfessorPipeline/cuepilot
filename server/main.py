"""CuePilot WebSocket protocol.

WS /ws/audio: send binary 16 kHz mono PCM16 little-endian frames. A failure
may be returned as {"type":"error","message":"..."}.

WS /ws/prompter:
  Server broadcasts {"type":"transcript","text":"...","final":true|false}.
  Send {"type":"answer_now"} to answer from the rolling transcript, or
  {"type":"question","text":"..."} for a manual question. Responses are
  {"type":"answer_start"}, zero or more {"type":"answer_delta","text":"..."},
  then {"type":"answer_end"}, sent only to the requesting client.
  Send {"type":"reload_notes"} to re-read notes; reply:
  {"type":"notes_reloaded","count":n}.
  Send {"type":"clear"} to clear the shared rolling transcript; reply:
  {"type":"cleared"}.
  Errors are {"type":"error","message":"..."}.
"""

import asyncio
from collections import deque
from contextlib import aclosing, asynccontextmanager
from json import JSONDecodeError

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response

from .config import REPO_ROOT, get_settings, load_notes_snapshot
from .llm import stream_cues
from .stt import StreamingTranscriber, TranscriptEvent
from .security import PrivateAccess


class ConnectionManager:
    def __init__(self) -> None:
        self.clients: dict[WebSocket, asyncio.Lock] = {}

    async def connect(self, socket: WebSocket) -> None:
        await socket.accept()
        self.clients[socket] = asyncio.Lock()

    def disconnect(self, socket: WebSocket) -> None:
        self.clients.pop(socket, None)

    async def send(self, socket: WebSocket, message: dict) -> bool:
        lock = self.clients.get(socket)
        if lock is None:
            return False
        async with lock:
            if socket not in self.clients:
                return False
            try:
                await socket.send_json(message)
            except (WebSocketDisconnect, RuntimeError, OSError):
                self.disconnect(socket)
                return False
            return True

    async def broadcast(self, message: dict) -> None:
        await asyncio.gather(*(self.send(socket, message) for socket in self.clients))


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    app.state.settings = settings
    try:
        app.state.notes = await asyncio.to_thread(load_notes_snapshot, settings)
    except (OSError, UnicodeError):
        app.state.notes = ("", 0)
    app.state.transcript = deque(maxlen=settings.rolling_transcript_lines)
    app.state.prompters = ConnectionManager()
    app.state.transcript_lock = asyncio.Lock()
    yield


app = FastAPI(lifespan=lifespan)
app.add_middleware(PrivateAccess)


@app.get("/health")
async def health():
    settings = app.state.settings
    return {
        "status": "ok",
        "stt_provider": settings.stt_provider,
        "notes_loaded": app.state.notes[1],
        "llm_model": settings.llm_model,
    }


@app.get("/favicon.ico", status_code=204, include_in_schema=False)
async def favicon():
    return Response(status_code=204)


@app.get("/")
async def index():
    path = REPO_ROOT / "client" / "web" / "index.html"
    if not path.is_file():
        raise HTTPException(404, "CuePilot web UI not found (client/web/index.html)")
    return FileResponse(path)


async def publish_transcript(events: list[TranscriptEvent]) -> None:
    if not events:
        return
    state = app.state
    async with state.transcript_lock:
        for event in events:
            if event.is_final:
                state.transcript.append(event.text)
            await state.prompters.broadcast({
                "type": "transcript", "text": event.text, "final": event.is_final,
            })


@app.websocket("/ws/audio")
async def audio(socket: WebSocket):
    try:
        await socket.accept()
    except (WebSocketDisconnect, OSError):
        return
    state = app.state
    transcriber = StreamingTranscriber(state.settings)
    try:
        while True:
            frame = await socket.receive()
            if frame["type"] == "websocket.disconnect":
                return
            pcm = frame.get("bytes")
            if pcm is None or len(pcm) % 2:
                await socket.send_json({"type": "error", "message": "Expected binary PCM16 frames."})
                continue
            try:
                events = await asyncio.to_thread(transcriber.feed, pcm)
            except RuntimeError as exc:
                await socket.send_json({"type": "error", "message": "Speech recognition failed. Check the local STT configuration."})
                await socket.close(code=1011)
                return
            await publish_transcript(events)
    except (WebSocketDisconnect, OSError):
        pass
    finally:
        await publish_transcript(await asyncio.to_thread(transcriber.close))


async def send_answer(socket: WebSocket, question: str | None) -> None:
    state = app.state
    send = state.prompters.send
    notes = state.notes[0]
    transcript_lines = list(state.transcript)
    if not await send(socket, {"type": "answer_start"}):
        return
    async with aclosing(stream_cues(notes, transcript_lines, question)) as answer:
        async for text in answer:
            if not await send(socket, {"type": "answer_delta", "text": text}):
                return
    await send(socket, {"type": "answer_end"})


@app.websocket("/ws/prompter")
async def prompter(socket: WebSocket):
    state = app.state
    manager = state.prompters
    try:
        await manager.connect(socket)
        while socket in manager.clients:
            try:
                command = await socket.receive_json()
            except (JSONDecodeError, KeyError, TypeError, UnicodeError):
                if not await manager.send(socket, {"type": "error", "message": "Expected a JSON command."}):
                    return
                continue
            kind = command.get("type") if isinstance(command, dict) else None
            if kind == "answer_now":
                await send_answer(socket, None)
            elif kind == "question" and isinstance(command.get("text"), str) and command["text"].strip():
                await send_answer(socket, command["text"].strip())
            elif kind == "reload_notes":
                try:
                    state.notes = await asyncio.to_thread(load_notes_snapshot, state.settings)
                except (OSError, UnicodeError):
                    await manager.send(socket, {"type": "error", "message": "Unable to reload Markdown notes."})
                else:
                    await manager.send(socket, {"type": "notes_reloaded", "count": state.notes[1]})
            elif kind == "clear":
                async with state.transcript_lock:
                    state.transcript.clear()
                await manager.send(socket, {"type": "cleared"})
            else:
                await manager.send(socket, {"type": "error", "message": "Invalid prompter command."})
    except (WebSocketDisconnect, OSError):
        pass
    finally:
        manager.disconnect(socket)
