"""CuePilot WebSocket protocol.

WS /ws/audio: send binary 16 kHz mono PCM16 little-endian frames. A failure
may be returned as {"type":"error","message":"..."}. Optional source query
parameter: mic (default), system, mixed. On acceptance the server sends
{"type":"status","source":"..."}. Odd-byte or text frames are rejected
with an error; subsequent valid frames remain usable. Close the socket to stop.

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
import re
import time

import anyio
from collections import deque
from contextlib import aclosing, asynccontextmanager
from json import JSONDecodeError

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response

from .config import REPO_ROOT, get_settings
from .interview import InterviewStore, router
from .llm import stream_cues
from .stt import StreamingTranscriber, TranscriptEvent
from .security import PrivateAccess


class ConnectionManager:
    def __init__(self) -> None:
        self.clients: dict[WebSocket, asyncio.Lock] = {}
        self.answer_locks: dict[WebSocket, asyncio.Lock] = {}
        self.auto_subscribers: set[WebSocket] = set()

    async def connect(self, socket: WebSocket) -> None:
        await socket.accept()
        self.clients[socket] = asyncio.Lock()
        self.answer_locks[socket] = asyncio.Lock()

    def disconnect(self, socket: WebSocket) -> None:
        self.clients.pop(socket, None)
        self.answer_locks.pop(socket, None)
        self.auto_subscribers.discard(socket)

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
        await asyncio.gather(*(self.send(socket, message) for socket in tuple(self.clients)))


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    app.state.settings = settings
    app.state.interview = await asyncio.to_thread(
        InterviewStore, settings.notes_dir, settings.rolling_transcript_lines
    )
    app.state.transcript = deque(maxlen=100)
    app.state.prompters = ConnectionManager()
    app.state.transcript_lock = asyncio.Lock()
    app.state.auto_tasks = set()
    app.state.last_auto_answer = float("-inf")
    try:
        yield
    finally:
        tasks = tuple(app.state.auto_tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


app = FastAPI(lifespan=lifespan)
app.add_middleware(PrivateAccess)
app.include_router(router)


@app.exception_handler(RequestValidationError)
async def invalid_request(request, exc):
    # Don't echo rejected prompts, notes, or questions back in validation details.
    return JSONResponse(status_code=422, content={"detail": "Invalid request."})


@app.get("/health")
async def health():
    settings = app.state.settings
    return {
        "status": "ok",
        "stt_provider": settings.stt_provider,
        "notes_loaded": app.state.interview.snapshot[1],
        "llm_model": settings.llm_model,
    }


@app.get("/favicon.ico", status_code=204, include_in_schema=False)
async def favicon():
    return Response(status_code=204)


WEB_ROOT = REPO_ROOT / "client" / "web"
QUESTION_WORD = re.compile(
    r"^(?:what|when|where|why|who|whom|whose|which|how|"
    r"can|could|would|will|should|do|does|did|is|are|was|were|have|has|had)\b",
    re.IGNORECASE,
)


@app.get("/")
async def index():
    return await static_file("index.html")


@app.get("/static/{path:path}", include_in_schema=False)
async def static_file(path: str):
    try:
        if "\\" in path or "\x00" in path or any(part in {"", ".", ".."} for part in path.split("/")):
            raise ValueError
        root = WEB_ROOT.resolve()
        if root != WEB_ROOT:
            raise ValueError
        target = (root / path).resolve()
        if not target.is_relative_to(root) or not target.is_file():
            raise ValueError
    except (ValueError, OSError, RuntimeError):
        raise HTTPException(404, "File not found.") from None
    return FileResponse(target)


async def auto_answer(subscribers: tuple[WebSocket, ...], inputs: tuple) -> None:
    await asyncio.gather(*(send_answer(socket, None, inputs) for socket in subscribers))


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
            text = event.text.strip()
            subscribers = tuple(state.prompters.auto_subscribers)
            now = time.monotonic()
            if (
                event.is_final and subscribers and state.interview.settings["auto_answer"]
                and now - state.last_auto_answer >= 20
                and (text.endswith("?") or QUESTION_WORD.match(text))
            ):
                state.last_auto_answer = now
                task = asyncio.create_task(auto_answer(subscribers, answer_inputs()))
                state.auto_tasks.add(task)
                task.add_done_callback(state.auto_tasks.discard)


@app.websocket("/ws/audio")
async def audio(socket: WebSocket):
    try:
        await socket.accept()
    except (WebSocketDisconnect, OSError):
        return
    source = socket.query_params.get("source", "mic")
    if source not in {"mic", "system", "mixed"}:
        try:
            await socket.send_json({"type": "error", "message": "Invalid audio source."})
            await socket.close(code=1008)
        except (WebSocketDisconnect, OSError):
            pass
        return
    state = app.state
    transcriber = StreamingTranscriber(state.settings)
    try:
        await socket.send_json({"type": "status", "source": source})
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
            except RuntimeError:
                await socket.send_json({"type": "error", "message": "Speech recognition failed. Check the local STT configuration."})
                await socket.close(code=1011)
                return
            await publish_transcript(events)
    except (WebSocketDisconnect, OSError):
        pass
    finally:
        # ASGI servers/test clients may cancel the connection task on disconnect.
        # Shield resource release and final-event delivery from that cancellation.
        with anyio.CancelScope(shield=True):
            await publish_transcript(await asyncio.to_thread(transcriber.close))


def answer_inputs() -> tuple:
    state = app.state
    store = state.interview
    preset_id = store.presets["active_preset_id"]
    settings = store.settings
    return (
        store.snapshot[0],
        list(state.transcript)[-settings["rolling_transcript_lines"]:],
        {
            "preset_prompt": store.preset(preset_id)["prompt"] if preset_id else None,
            "answer_size": settings["answer_size"],
            "answer_style": settings["answer_style"],
        },
    )


async def send_answer(socket: WebSocket, question: str | None, inputs: tuple | None = None) -> None:
    manager = app.state.prompters
    lock = manager.answer_locks.get(socket)
    if lock is None:
        return
    async with lock:
        notes, transcript_lines, options = inputs if inputs is not None else answer_inputs()
        if not await manager.send(socket, {"type": "answer_start"}):
            return
        try:
            async with aclosing(stream_cues(notes, transcript_lines, question, **options)) as answer:
                async for text in answer:
                    if not await manager.send(socket, {"type": "answer_delta", "text": text}):
                        return
        except Exception:
            await manager.send(socket, {"type": "error", "message": "Cue generation failed."})
        await manager.send(socket, {"type": "answer_end"})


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
            elif kind == "auto_subscribe":
                manager.auto_subscribers.add(socket)
            elif kind == "reload_notes":
                try:
                    state.interview.reload_notes()
                except OSError:
                    await manager.send(socket, {"type": "error", "message": "Unable to reload notes."})
                else:
                    await manager.send(socket, {"type": "notes_reloaded", "count": state.interview.snapshot[1]})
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
