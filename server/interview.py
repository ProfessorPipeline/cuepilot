"""Private interview configuration and notes APIs."""

import json
import os
import re
import stat
from email import policy
from email.parser import BytesParser
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError, field_validator

from .config import REPO_ROOT

router = APIRouter(prefix="/api")
EXAMPLE = "example_presentation.md"
MAX_NOTE = 512 * 1024
NOTE_EXTENSIONS = {".md", ".txt"}
SAFE_FILENAME = re.compile(r"[A-Za-z0-9._ -]+")
AnswerSize = Literal["concise", "balanced", "detailed"]
AnswerStyle = Literal["bullets", "spoken", "star", "custom_strict"]
RollingLines = Annotated[int, Field(strict=True, ge=1, le=100)]


class PresetContext(BaseModel):
    role: str
    topic: str
    focus: str


class PresetInput(BaseModel):
    name: str
    role_tag: str
    mode: Literal["quick", "custom"]
    prompt: str = Field(max_length=20000)
    settings: PresetContext

    @field_validator("name")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Name must not be blank")
        return value


class InterviewSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answer_size: AnswerSize = "balanced"
    answer_style: AnswerStyle = "bullets"
    auto_answer: StrictBool = False
    rolling_transcript_lines: RollingLines = 12


class NoteToggle(BaseModel):
    enabled: StrictBool


class NoteUpload(BaseModel):
    filename: str
    text: str


def atomic_write(path: Path, payload: bytes) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
            handle.close()
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def save_json(path: Path, value) -> None:
    atomic_write(path, json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8"))


def read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        save_json(path, default)
        return default


def safe_filename(value: str) -> str:
    if (
        not SAFE_FILENAME.fullmatch(value)
        or value != value.strip()
        or len(value) > 255
        or Path(value).suffix.lower() not in NOTE_EXTENSIONS
    ):
        raise HTTPException(400, "Invalid note filename.")
    return value


def sanitize_upload_filename(value: str) -> str:
    if (
        any(char in value for char in ("/", "\\", "\x00"))
        or re.match(r"^[A-Za-z]:", value.strip())
        or Path(value).suffix.lower() not in NOTE_EXTENSIONS
    ):
        raise HTTPException(400, "Invalid note filename.")
    return safe_filename(re.sub(r"[^A-Za-z0-9._ -]", "_", value.strip()))


def read_note(path: Path) -> bytes:
    # O_NOFOLLOW also protects the open if a file is replaced after enumeration.
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise OSError("Not a regular note file.")
        payload = handle.read(MAX_NOTE + 1)
        if len(payload) > MAX_NOTE:
            raise OSError("Note too large.")
        return payload


class InterviewStore:
    def __init__(self, notes_dir: Path, rolling_lines: int):
        self.data_dir = Path(os.getenv("CUEPILOT_DATA_DIR", str(REPO_ROOT / "data")))
        self.notes_dir = notes_dir
        self.presets_path = self.data_dir / "presets.json"
        self.settings_path = self.data_dir / "settings.json"
        self.notes_state_path = self.data_dir / "notes_state.json"
        self.presets = read_json(self.presets_path, {
            "presets": [{
                "id": "sample-interview",
                "name": "Sample interview",
                "role_tag": "General",
                "mode": "quick",
                "prompt": "Help the speaker answer interview questions using the available evidence.",
                "settings": {"role": "", "topic": "", "focus": ""},
            }],
            "active_preset_id": None,
        })
        self.settings = InterviewSettings.model_validate(read_json(
            self.settings_path,
            InterviewSettings(rolling_transcript_lines=min(100, max(1, rolling_lines))).model_dump(),
        )).model_dump()
        self.notes_state = read_json(self.notes_state_path, {})
        self.reload_notes()

    def preset(self, preset_id: str) -> dict:
        for preset in self.presets["presets"]:
            if preset["id"] == preset_id:
                return preset
        raise HTTPException(404, "Preset not found.")

    def update_presets(self, *, presets=None, active=...) -> None:
        value = {
            "presets": self.presets["presets"] if presets is None else presets,
            "active_preset_id": self.presets["active_preset_id"] if active is ... else active,
        }
        save_json(self.presets_path, value)
        self.presets = value

    def names(self):
        try:
            paths = sorted(self.notes_dir.iterdir())
        except FileNotFoundError:
            return
        for path in paths:
            if path.suffix.lower() in NOTE_EXTENSIONS and not path.is_symlink() and path.is_file():
                yield path.name

    def note_meta(self, name: str, payload: bytes, content: str) -> dict:
        return {
            "filename": name,
            "size": len(payload),
            "chars": len(content),
            "enabled": self.notes_state.get(name, True),
            "example": name == EXAMPLE,
        }

    def note_text(self, name: str) -> tuple[bytes, str]:
        path = self.notes_dir / name
        if path.is_symlink() or not path.is_file():
            raise HTTPException(404, "Note not found.")
        try:
            payload = read_note(path)
            return payload, payload.decode("utf-8")
        except (OSError, UnicodeError):
            raise HTTPException(400, "Unable to read note.") from None

    def note(self, name: str) -> dict:
        payload, content = self.note_text(name)
        return self.note_meta(name, payload, content)

    def reload_notes(self) -> None:
        listing = []
        enabled = []
        for name in self.names():
            try:
                payload = read_note(self.notes_dir / name)
                content = payload.decode("utf-8")
            except (OSError, UnicodeError):
                continue
            meta = self.note_meta(name, payload, content)
            listing.append(meta)
            if meta["enabled"]:
                enabled.append(f"## {name}\n{content}")
        self.notes = listing
        self.snapshot = ("\n\n".join(enabled), len(enabled))

    def set_note_state(self, value: dict) -> None:
        save_json(self.notes_state_path, value)
        self.notes_state = value


@router.get("/presets")
async def get_presets(request: Request):
    return request.app.state.interview.presets


@router.post("/presets", status_code=201)
async def create_preset(request: Request, body: PresetInput):
    store = request.app.state.interview
    preset = {"id": uuid4().hex, **body.model_dump()}
    store.update_presets(presets=[*store.presets["presets"], preset])
    return preset


@router.put("/presets/{preset_id}")
async def update_preset(request: Request, preset_id: str, body: PresetInput):
    store = request.app.state.interview
    old = store.preset(preset_id)
    preset = {"id": preset_id, **body.model_dump()}
    store.update_presets(presets=[preset if item is old else item for item in store.presets["presets"]])
    return preset


@router.delete("/presets/{preset_id}", status_code=204)
async def delete_preset(request: Request, preset_id: str):
    store = request.app.state.interview
    old = store.preset(preset_id)
    active = store.presets["active_preset_id"]
    store.update_presets(
        presets=[item for item in store.presets["presets"] if item is not old],
        active=None if active == preset_id else active,
    )
    return Response(status_code=204)


async def broadcast_settings(state) -> None:
    store = state.interview
    await state.prompters.broadcast({
        "type": "settings_changed",
        "active_preset_id": store.presets["active_preset_id"],
        "settings": store.settings,
    })


@router.post("/presets/{preset_id}/activate")
async def activate_preset(request: Request, preset_id: str):
    state = request.app.state
    state.interview.preset(preset_id)
    state.interview.update_presets(active=preset_id)
    await broadcast_settings(state)
    return {"active_preset_id": preset_id}


@router.get("/settings")
async def get_interview_settings(request: Request):
    return request.app.state.interview.settings


@router.put("/settings")
async def update_interview_settings(request: Request, body: dict):
    state = request.app.state
    store = state.interview
    try:
        value = InterviewSettings.model_validate({**store.settings, **body}).model_dump()
    except ValidationError:
        raise HTTPException(422, "Invalid settings.") from None
    save_json(store.settings_path, value)
    store.settings = value
    await broadcast_settings(state)
    return value


@router.get("/notes")
async def list_notes(request: Request):
    store = request.app.state.interview
    store.reload_notes()
    return {"notes": store.notes}


async def upload_payload(request: Request) -> tuple[str, bytes]:
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type not in {"application/json", "multipart/form-data"}:
        raise HTTPException(400, "Expected JSON or multipart form data.")
    # JSON may represent each UTF-8 byte in a six-character escape.
    limit = (6 * MAX_NOTE if content_type == "application/json" else MAX_NOTE) + 16384
    buffer = bytearray()
    async for chunk in request.stream():
        if len(buffer) + len(chunk) > limit:
            raise HTTPException(413, "Note exceeds 512 KB.")
        buffer.extend(chunk)
    try:
        if content_type == "application/json":
            note = NoteUpload.model_validate_json(buffer)
            return note.filename, note.text.encode("utf-8")
        header = request.headers["content-type"]
        if "\r" in header or "\n" in header:
            raise ValueError
        message = BytesParser(policy=policy.default).parsebytes(
            b"Content-Type: " + header.encode("ascii") + b"\r\n\r\n" + buffer
        )
        if not message.is_multipart() or message.defects:
            raise ValueError
        files = [
            part for part in message.iter_parts()
            if part.get_content_disposition() == "form-data"
            and part.get_param("name", header="content-disposition") == "file"
        ]
        if len(files) != 1 or files[0].is_multipart():
            raise ValueError
        part = files[0]
        # The MIME parser unescapes quoted parameters; reject raw backslashes
        # before they can disguise a Windows path as a basename.
        if any("\\" in raw for key, raw in part.raw_items() if key.lower() == "content-disposition"):
            raise ValueError
        filename, payload = part.get_filename(), part.get_payload(decode=True)
        if not filename or payload is None or part.defects:
            raise ValueError
        return filename, payload
    except (ValueError, UnicodeError):
        raise HTTPException(400, "Invalid note upload.") from None


@router.post("/notes/upload", status_code=201)
async def upload_note(request: Request):
    name, payload = await upload_payload(request)
    name = sanitize_upload_filename(name)
    if name == EXAMPLE:
        raise HTTPException(403, "The example note cannot be overwritten.")
    if len(payload) > MAX_NOTE:
        raise HTTPException(413, "Note exceeds 512 KB.")
    try:
        content = payload.decode("utf-8")
    except UnicodeError:
        raise HTTPException(400, "Note must be UTF-8 text.") from None
    store = request.app.state.interview
    path = store.notes_dir / name
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise HTTPException(400, "Invalid note filename.")
    atomic_write(path, payload)
    store.reload_notes()
    return store.note_meta(name, payload, content)


@router.get("/notes/{filename:path}")
def preview_note(request: Request, filename: str):
    name = safe_filename(filename)
    _, content = request.app.state.interview.note_text(name)
    return {"filename": name, "text": content}


@router.patch("/notes/{filename:path}", status_code=200)
async def toggle_note(request: Request, filename: str, body: NoteToggle):
    name = safe_filename(filename)
    store = request.app.state.interview
    meta = store.note(name)
    store.set_note_state({**store.notes_state, name: body.enabled})
    store.reload_notes()
    return {**meta, "enabled": body.enabled}


@router.delete("/notes/{filename:path}", status_code=204)
async def delete_note(request: Request, filename: str):
    name = safe_filename(filename)
    if name == EXAMPLE:
        raise HTTPException(403, "The example note cannot be deleted.")
    store = request.app.state.interview
    path = store.notes_dir / name
    if path.is_symlink() or not path.is_file():
        raise HTTPException(404, "Note not found.")
    path.unlink()
    if name in store.notes_state:
        store.set_note_state({key: value for key, value in store.notes_state.items() if key != name})
    store.reload_notes()
    return Response(status_code=204)
