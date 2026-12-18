"""Static sanity checks for the frontend in client/web/ (API_CONTRACT: Frontend rules).

These read files as text; no browser is started.
"""

import re
from pathlib import Path

import pytest

from server.config import REPO_ROOT

WEB = REPO_ROOT / "client" / "web"
TEXT_SUFFIXES = {".html", ".js", ".css", ".mjs"}


def _web_files():
    return sorted(p for p in WEB.rglob("*") if p.is_file() and p.suffix in TEXT_SUFFIXES)


def _all_source():
    files = _web_files()
    assert files, "client/web has no HTML/JS/CSS files"
    return "\n".join(p.read_text(encoding="utf-8") for p in files)


def test_web_directory_exists():
    assert WEB.is_dir()
    assert (WEB / "index.html").is_file()


def test_document_picture_in_picture_present():
    assert "documentPictureInPicture" in _all_source()


def test_window_open_fallback_present():
    assert "window.open(" in _all_source()


def test_broadcast_channel_used():
    assert "BroadcastChannel" in _all_source()


def test_no_external_http_urls():
    # Only the local-file/relative references are allowed. Matches any
    # http:// or https:// occurrence, including CDN script/link/img hosts.
    # Loopback hosts (localhost / 127.0.0.1) are local, not external, and are
    # allowed (e.g. a user-facing hint showing the local server URL).
    loopback = re.compile(r"^https?://(localhost|127\.0\.0\.1)(:\d+)?(/|$)")
    offenders = []
    for path in _web_files():
        for match in re.finditer(r"https?://[^\s\"'<>)]+", path.read_text(encoding="utf-8")):
            url = match.group(0)
            if not loopback.match(url + "/"):
                offenders.append(f"{path.name}: {url}")
    assert not offenders, offenders


def test_no_external_protocol_relative_urls():
    offenders = []
    for path in _web_files():
        for match in re.finditer(r"(?:src|href)\s*=\s*[\"']//[^\"']+", path.read_text(encoding="utf-8")):
            offenders.append(f"{path.name}: {match.group(0)}")
    assert not offenders, offenders


FORBIDDEN_WORDS = [
    "payment", "pricing", "upgrade", "login", "log in", "sign in",
    "phone", "assessment", "mock", "predict", "duo",
]


@pytest.mark.parametrize("word", FORBIDDEN_WORDS)
def test_no_forbidden_product_strings(word):
    # Whole-word, case-insensitive match against visible source text.
    pattern = re.compile(rf"\b{re.escape(word)}\b", re.IGNORECASE)
    hits = []
    for path in _web_files():
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if pattern.search(line):
                hits.append(f"{path.name}:{lineno}: {line.strip()[:120]}")
    assert not hits, hits


def test_source_query_param_used_for_audio():
    source = _all_source()
    assert "?source=" in source or "source=" in source
    assert "/ws/audio" in source


def test_audio_handles_status_error_and_close_codes():
    source = _all_source()
    assert "/ws/audio" in source
    for needle in ("status", "error", "1008", "1011"):
        assert needle in source, f"audio client does not reference {needle}"


def test_no_endless_retry_on_policy_or_stt_close():
    source = _all_source()
    # The client must not reconnect unconditionally; it needs a bounded or
    # code-aware retry. Check that close codes are inspected.
    assert "1008" in source and "1011" in source
