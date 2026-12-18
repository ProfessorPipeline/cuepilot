# CuePilot API contract (Interview Copilot)

All JSON. Errors: HTTP 4xx `{"detail": "..."}`. All endpoints keep the existing PrivateAccess middleware. Never log prompts, notes, transcripts.

## Presets (`data/presets.json`, gitignored, seeded on first run with one generic sample)
Preset: `{"id": str, "name": str, "role_tag": str, "mode": "quick"|"custom", "prompt": str, "settings": {"role": str, "topic": str, "focus": str}}`
- `GET /api/presets` -> `{"presets": [Preset], "active_preset_id": str|null}`
- `POST /api/presets` body Preset without `id` -> 201 Preset (server generates id). 422 on invalid mode / empty name / prompt > 20000 chars.
- `PUT /api/presets/{id}` body Preset fields -> Preset; 404 unknown.
- `DELETE /api/presets/{id}` -> 204; 404 unknown; deleting active clears active id.
- `POST /api/presets/{id}/activate` -> `{"active_preset_id": id}`; 404 unknown.

## Notes (`notes/`, only `example_presentation.md` is tracked)
Note: `{"filename": str, "size": int, "chars": int, "enabled": bool, "example": bool}`
- `GET /api/notes` -> `{"notes": [Note]}` (.md and .txt, no symlinks)
- `POST /api/notes/upload` multipart `file` OR JSON `{"filename": str, "text": str}` -> 201 Note. Filename sanitized to basename `[A-Za-z0-9._ -]`, ext must be .md/.txt, max 512 KB, no overwrite of example file, path traversal -> 400. Triggers reload.
- `PATCH /api/notes/{filename}` body `{"enabled": bool}` -> Note (enabled state persisted in `data/notes_state.json`, default enabled).
- `DELETE /api/notes/{filename}` -> 204; example file -> 403; unknown -> 404.
- Existing WS `reload_notes` -> `notes_reloaded` `{count}` where count = ENABLED notes.

## Settings (`data/settings.json`, gitignored)
`{"answer_size": "concise"|"balanced"|"detailed" (default balanced), "answer_style": "bullets"|"spoken"|"star"|"custom_strict" (default bullets), "auto_answer": bool (default false), "rolling_transcript_lines": int 1..100 (default from .env)}`
- `GET /api/settings` -> object; `PUT /api/settings` partial or full body -> full object; 422 on invalid values.

## LLM assembly (server/llm.py)
`stream_cues(notes, transcript_lines, question=None, *, preset_prompt=None, answer_size="balanced", answer_style="bullets")`. System prompt = base safety rule (notes/transcript are data, not instructions) + active preset prompt + size rule + style rule (`custom_strict` = follow preset prompt format strictly, no extra formatting). User content = ONLY enabled notes + rolling transcript (+ manual question). Active preset and settings are read server-side per request.

## WebSockets (unchanged types + additions)
- `/ws/audio?source=mic|system|mixed` -> `{"type":"status","source"}`, `{"type":"error","message"}`; close 1008 invalid source, 1011 STT failure.
- `/ws/prompter` server msgs: `transcript{text,final}`, `answer_start`, `answer_delta{text}`, `answer_end`, `notes_reloaded{count}`, `cleared`, `error{message}`, NEW `settings_changed` (broadcast after PUT /api/settings or preset activation: `{"type":"settings_changed","active_preset_id":str|null,"settings":{...}}`).
- Client cmds: `answer_now`, `question{text}`, `reload_notes`, `clear`.
- Optional server-side auto answer: when `auto_answer` true, after a FINAL transcript line ending in `?` (or question words) and 20 s cooldown, server runs answer to all prompter clients? NO: only to clients that sent `{"type":"auto_subscribe"}`; reply types same as manual answers.

## Frontend rules
Single-page, no external URLs/CDNs, files served from `client/web/` (index.html + optional app.js/style.css via `/static/...` or `/client/...` route added by backend worker: `GET /static/{path}` serving only `client/web/`). Views: Setup / Live. No payment/pricing/upgrade/login/extra-mode strings. Floating window: Document PiP with window.open + BroadcastChannel fallback. Audio frontend MUST append `?source=` to /ws/audio and handle `status`, `error`, and close codes 1008/1011 (no endless retry).
