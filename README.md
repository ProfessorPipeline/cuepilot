# CuePilot

Real-time interview and presentation copilot powered by Raspberry Pi 5, local streaming speech-to-text (Moonshine Voice), and any OpenAI-compatible LLM endpoint (OpenClaw, Ollama, OpenAI, GitHub Copilot, Gemini).

## Features

- **4-Step Interview Setup**: Configure Preset & Prompt, Documents, Answer Settings, and Audio & Launch in one place.
- **Saved Presets**: Create, search, edit, rename, duplicate, delete, and activate interview presets (`quick` role/topic/focus or `custom` prompt).
- **Document Uploads & Toggles**: Upload `.md` / `.txt` notes (drag-and-drop or file picker, up to 512 KB), toggle individual files on/off, and delete custom notes (`notes/example_presentation.md` is protected).
- **Answer Settings**: Tune `answer_size` (`concise`, `balanced`, `detailed`), `answer_style` (`bullets`, `spoken`, `star`, `custom_strict`), `auto_answer` (20s cooldown on final questions), and `rolling_transcript_lines` (`1–100`).
- **System Audio Modes**: Capture `mic`, `system` (tab/screen audio), or `mixed` (mic + system) 16 kHz mono PCM16 audio in the browser, with a pre-flight **Test audio** meter.
- **Floating Window**: Always-on-top Document Picture-in-Picture (Chrome/Edge) with automatic `window.open` + `BroadcastChannel` popup fallback.

## Setup

From the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `.env` with your `LLM_BASE_URL`, `LLM_API_KEY`, and `LLM_MODEL` (e.g. `http://127.0.0.1:18789/v1` for a local OpenClaw Gateway).

## Service Commands

Run the FastAPI server:

```bash
.venv/bin/uvicorn server.main:app --host 127.0.0.1 --port 8000
```

If using systemd (`cuepilot.service`):

```bash
sudo systemctl status cuepilot
sudo systemctl restart cuepilot
journalctl -u cuepilot -f
```

## Launching & Floating Window

Browser audio capture and Document Picture-in-Picture require a secure context (`http://localhost:8000` or HTTPS). When running on a Raspberry Pi, forward port `8000` over SSH:

```bash
ssh -N -L 8000:127.0.0.1:8000 john@<pi-ip>
```

Then open `http://localhost:8000` in Chrome or Edge. Click **Float** (or **Launch & Float**) to open the Document PiP window; browsers without Document PiP fall back to a standard popup synced via `BroadcastChannel`.

## Keyboard Shortcuts

Available when focus is not inside an input, button, or open dialog:

- `Space`: Start / stop audio capture
- `A`: Answer Now (from rolling transcript)
- `F`: Open Floating Window
- `R`: Reload enabled notes

## Tests

```bash
PYTHONPATH=. .venv/bin/pytest -q
```

## Privacy & Gitignore

- `data/` (`presets.json`, `settings.json`, `notes_state.json`), `.env`, and personal `notes/*.md` / `notes/*.txt` files are gitignored; only `notes/example_presentation.md` is tracked.
- Prompts, notes, and transcripts are never logged by the server or validation error handlers.
- All endpoints are protected by `PrivateAccess` middleware.
