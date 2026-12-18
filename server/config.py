"""Application settings and Markdown notes loading."""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    llm_base_url: str = "http://127.0.0.1:18789/v1"
    llm_api_key: str = field(default="placeholder", repr=False)
    llm_model: str = "openclaw/default"
    stt_provider: str = "moonshine"
    stt_language: str = "en"
    audio_sample_rate: int = 16000
    notes_dir: Path = REPO_ROOT / "notes"
    rolling_transcript_lines: int = 12


def get_settings() -> Settings:
    load_dotenv(REPO_ROOT / ".env")
    return Settings(
        llm_base_url=os.getenv("LLM_BASE_URL", "http://127.0.0.1:18789/v1"),
        llm_api_key=os.getenv("LLM_API_KEY", "placeholder"),
        llm_model=os.getenv("LLM_MODEL", "openclaw/default"),
        stt_provider=os.getenv("STT_PROVIDER", "moonshine"),
        stt_language=os.getenv("STT_LANGUAGE", "en"),
        audio_sample_rate=int(os.getenv("AUDIO_SAMPLE_RATE", "16000")),
        notes_dir=(REPO_ROOT / os.getenv("NOTES_DIR", "notes")).resolve(),
        rolling_transcript_lines=int(os.getenv("ROLLING_TRANSCRIPT_LINES", "12")),
    )


def load_notes_snapshot(settings: Settings) -> tuple[str, int]:
    files = sorted(path for path in settings.notes_dir.glob("*.md") if path.is_file() and not path.is_symlink())
    return "\n\n".join(
        f"## {path.name}\n{path.read_text(encoding='utf-8')}" for path in files
    ), len(files)


def load_notes(settings: Settings) -> str:
    return load_notes_snapshot(settings)[0]
