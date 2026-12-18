# CuePilot

Real-time presentation and interview copilot powered by Raspberry Pi 5, local streaming speech-to-text (Moonshine Voice), and any OpenAI-compatible LLM endpoint (OpenClaw, Ollama, OpenAI, GitHub Copilot, Gemini).

## Features

- Glanceable dark-mode prompter with live partial and final transcripts.
- Streamed bullet-point answers, on demand from the transcript or a typed question.
- Local Markdown talking points with a **Reload Notes** control.
- Optional browser microphone streaming; no frontend dependencies or CDN.

## Architecture

A Raspberry Pi 5 runs the FastAPI backend. Browser or external audio clients send
16 kHz mono PCM16 to the server, where Moonshine runs speech recognition locally.
CuePilot uses recent transcript lines and relevant presentation context to request
an answer from an OpenAI-compatible LLM. For example, an OpenClaw Gateway running
on the same Pi can be reached at `http://127.0.0.1:18789/v1`. The browser receives
transcript and answer updates over a separate WebSocket.

## Requirements

- Raspberry Pi 5, Python 3 with `venv`, and `pip`.
- A reachable OpenAI-compatible LLM endpoint and any required credentials.
- A modern browser. Browser mic capture also needs microphone permission and a
  secure context (see below).

## Setup

From the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

For OpenClaw, set `LLM_BASE_URL` to the Gateway's OpenAI-compatible base URL and
paste your **OpenClaw Gateway token** into `LLM_API_KEY` in your local `.env`.
Set `LLM_MODEL` to a model identifier accepted by your endpoint. Never commit
`.env` or paste a real token into documentation or notes.

## Configuration

| Variable | Value or example | Purpose |
| --- | --- | --- |
| `LLM_BASE_URL` | `http://127.0.0.1:18789/v1` | API base URL as seen from the Pi; loopback works only when the Gateway is on the Pi. |
| `LLM_API_KEY` | Your provider credential | For OpenClaw, use the Gateway token. |
| `LLM_MODEL` | Provider-specific model ID | Model to request from the configured endpoint. |
| `STT_PROVIDER` | `moonshine` | Local speech-to-text provider. |
| `STT_LANGUAGE` | `en` | Speech recognition language. |
| `AUDIO_SAMPLE_RATE` | `16000` | Audio sample rate in Hz. The browser sends 16 kHz PCM. |
| `NOTES_DIR` | `notes` | Directory containing Markdown notes. |
| `ROLLING_TRANSCRIPT_LINES` | `12` | Number of recent transcript lines kept for answer context. |

## Notes

Put talking points in `notes/*.md`. Only `notes/example_presentation.md` is tracked;
keep your own notes local. Select **Reload Notes** in the prompter after editing
them.

## Run

With the virtual environment active and from the repository root:

```bash
uvicorn server.main:app --host 0.0.0.0 --port 8000
```

Open `http://<pi-ip>:8000` from a browser on the same LAN. You can type a question
and click **Send**, or click **Answer Now** to request an answer based on the
recent transcript.

## Service (`cuepilot.service`)

Manage the user-level systemd service with:

```bash
systemctl --user status cuepilot.service
systemctl --user start cuepilot.service
systemctl --user stop cuepilot.service
systemctl --user restart cuepilot.service
journalctl --user -u cuepilot.service -f
```

## Tests

Run the test suite from the repository root:

```bash
.venv/bin/python -m pytest tests
```

## Endpoints

| Endpoint | Purpose |
| --- | --- |
| `GET /` | Standalone prompter UI. |
| `GET /health` | Backend health endpoint. |
| `WS /ws/audio` | Accepts binary 16 kHz mono signed PCM16, little-endian. |
| `WS /ws/prompter` | JSON updates and controls for the prompter. |

### Browser microphone and HTTPS

**Start Mic** captures from the device running the browser. Browsers generally
do not allow microphone capture at a plain HTTP LAN IP. Use trusted HTTPS (with
WebSocket upgrades forwarded to both WS endpoints), or use
`http://localhost:8000` when browsing on the Pi itself. The UI selects `wss://`
automatically on HTTPS and `ws://` on HTTP. Transcript display and typed
questions do not require microphone permission.

## Troubleshooting

- **Prompter disconnected:** Check `/health`, confirm the Pi IP and port, and
  verify that any reverse proxy forwards WebSocket upgrades.
- **No transcript:** Check browser microphone permission, secure-context status,
  and the selected input. For external clients, verify the PCM format above.
  Check the backend logs for speech recognition errors.
- **No answer:** Try a typed question. Check that the LLM service is reachable
  from the Pi, uses the right base URL and model, and accepts the configured
  credential.
- **Notes not reflected:** Confirm the files end in `.md`, check `NOTES_DIR`,
  then select **Reload Notes**.

## Privacy

Microphone audio is sent to the Pi for local speech recognition. Transcript
excerpts, typed questions, and note content used as context may be sent to the
configured LLM endpoint. Check that provider's data handling before using
CuePilot with sensitive material. Keep the service on a trusted network; plain
HTTP does not encrypt browser traffic.
