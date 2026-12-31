# Zorva Browser Extension — Engineering Handover

## 1. Setup

1. Install **ffmpeg** on `PATH` and configure `.env` (including `GEMINI_API_KEY`, `DEEPGRAM_API_KEY` or local Whisper, and `EXTENSION_IDS=<chrome-extension-id>`).
2. Start the backend: `.venv\Scripts\python.exe run.py` (listens on `http://localhost:8000`).
3. In Chrome (`chrome://extensions`), enable **Developer mode**, click **Load unpacked**, and select `extension\`.
4. Copy the extension ID into `EXTENSION_IDS` in `.env` and restart the backend.
5. Open `http://localhost:8000/app`, sign in, go to **Settings**, and click **Connect extension** (or click **Generate extension token** and paste it into **Extension options**).
6. In **Extension options**, click **Grant microphone** so Chrome grants mic permission before the first recording.

## 2. How It Works

1. **Popup (`popup.js` / `popup.html`)**: Checks `platformOf(tab.url)` (Google Meet, Zoom web, Teams web; returns `null` on invalid URLs). Requires the consent checkbox before enabling **Start recording**. Displays pending/failed local recordings and a **Retry upload** button.
2. **Service worker (`background.js`)**: Coordinates `start`, `stop`, `retry`, `externally_connectable` (`zorva-connect`), alarms (`zorva-retry` every 5 min, `zorva-probe` at 30 s), and tab lifecycle events (`tabs.onRemoved`, `tabs.onUpdated`, `tabCapture.onStatusChanged`).
3. **Offscreen recorder (`offscreen.js` / `store.js`)**: Mixes mic (left channel) and tab audio (right channel) into `audio/webm;codecs=opus` at 96 kbps. Writes 1-second chunks to IndexedDB (`zorva-recorder`) on `writes`, while buffering and uploading parts every ~15 seconds to `POST /uploads/{upload_id}/parts/{n}` on a separate `liveChain`.
4. **Stop & fallback (`offscreen.js`)**: On stop (`onStopped`), flushes the tail, creates the meeting (`POST /meetings`), and calls `POST /meetings/{id}/upload-complete`. Deletes IndexedDB data only on HTTP 202; on any other result, falls back to full upload (`POST /meetings/{id}/upload-audio`). HTTP 401/403 and 400/413/415/422 are marked `failed` (no auto-retry; manual **Retry upload** still works). Discarded recordings call `DELETE /uploads/{upload_id}`.
5. **Post-processing (`app/processing.py`)**: Both extension uploads (`routes.py`) and bot recordings (`coordinator.py`) run `run_post_processing(meeting_id, audio_path)` -> Deepgram (or local Whisper) -> Gemini notes & summary.
6. **Token scoping & source tracking**: Extension tokens use `user_agent="zorva-extension-upload"` and are restricted in `get_optional_user` to `GET /system/auth-status`, `POST /meetings`, `POST /meetings/{id}/upload-audio`, `POST /meetings/{id}/upload-complete`, `POST /uploads/{upload_id}/parts/{n}`, and `DELETE /uploads/{upload_id}`. `Note.jsx` displays a **Browser extension** pill when `Meeting.source === "EXTENSION"`.

## 3. File Map

- **Extension (`extension/`)**: `manifest.json`, `background.js`, `offscreen.js`, `offscreen.html`, `store.js`, `popup.js`, `popup.html`, `options.js`, `options.html`, `content-meet.js`, `README.md`.
- **Backend (`app/`)**:
  - `app/api/auth.py` — extension token scoping (`zorva-extension*`) and CSRF origin checks.
  - `app/api/routes.py` — `/meetings/{id}/upload-audio`, `/meetings/{id}/upload-complete`, `/uploads/{upload_id}/parts/{n}`, `DELETE /uploads/{upload_id}`, `/system/extension-token`, `/system/extension-token/revoke`.
  - `app/api/notepad_routes.py` — `enhance_meeting` and `_lines_from_markdown` (preserving `section`).
  - `app/database/models.py` & `app/database/database.py` — `Meeting.source` computation and `delete_user_extension_sessions`.
  - `app/processing.py` & `app/main.py` — `run_post_processing`, `delete_old_incoming(2)` at startup, `uploads_router`.
  - `app/meet/coordinator.py` — delegates post-processing to `run_post_processing`.
- **Webapp (`webapp/src/pages/`)**: `Settings.jsx` (Connect, Generate, Revoke), `Note.jsx` ("Browser extension" pill).
- **Tests (`tests/`)**: `test_extension_upload.py`, `test_chunked_upload.py`, `test_audio.py`, `test_transcription.py`, `test_summarization.py`.

## 4. What Was Built

- Enhanced notes and markdown fallback preserve `"section"` headings.
- HTTP 401/403 treated as permanent in `offscreen.js` (no auto-retry; manual retry preserved) and `platformOf` handles invalid URLs safely.
- Scoped extension tokens (`zorva-extension-upload`, also restricting legacy `zorva-extension` tokens) and `POST /system/extension-token/revoke` with Settings UI.
- One-click **Connect extension** via `externally_connectable` (`zorva-connect`) with manual token fallback.
- Non-DB `Meeting.source` (`"EXTENSION"` via `source.txt`, `"BOT"`, or `null`) and **Browser extension** pill in `Note.jsx`.
- Live 15-second chunked upload (`POST /uploads/{id}/parts/{n}`, `DELETE /uploads/{id}`, `POST /meetings/{id}/upload-complete`) with full-upload fallback and 2-day startup cleanup.
- Unified bot coordinator post-processing onto `app.processing.run_post_processing`.

> **Testing note:** The latest changes have automated tests only (`pytest` and `node --check`); they have not yet been manually tested end-to-end in a live Chrome meeting.

## 5. Next Steps

1. **Merge the PR** (`feat/extension-zoom-teams-web`).
2. **Choose a Chrome Web Store account** and fill in the `TODO` contact/entity details in `docs/extension/PRIVACY.md`.
3. **Configure hosted server origin** (when deploying): add the production origin to `extension/manifest.json` (`externally_connectable.matches` and `host_permissions`), `ALLOWED_CONNECT_ORIGINS` in `extension/background.js`, and the server's CSRF/origin check (`app/api/auth.py` / `EXTENSION_IDS`).
4. **Source marker rationale**: `Meeting.source` is intentionally backed by `meetings_dir/<id>/source.txt` rather than a database column because SQLite migrations auto-run at startup.
5. **Add request timeout to live upload**: Add an `AbortController` timeout to the `fetch` calls in `extension/offscreen.js` (`flushLivePart` / `tryCompleteLiveUpload`) so a stalled connection trips fallback promptly.
6. **Bot empty-transcript behavior**: Bot recordings with no speech now end in `BotState.ERROR` (via `run_post_processing`) instead of `COMPLETED`.
7. **Typed notes vs. automatic notes**: Automatic notes generated during `run_post_processing` ignore the user's typed `my_notes` until the user clicks **Enhance** (`POST /meetings/{id}/enhance`).
8. **Unused page**: `webapp/src/pages/MeetingDetail.jsx` currently has no route in `webapp/src/App.jsx`.
9. **Reported security items to address**:
   - Remove or gate the `testclient` `User-Agent` auth fallback in `app/api/auth.py` (`get_current_user`).
   - Add authentication (`get_current_user`) and ownership checks to `/accounts` routes in `app/api/routes.py`.
10. **Scope**: Desktop meeting apps (Zoom desktop, Teams desktop) remain out of scope; only browser tabs are captured.
