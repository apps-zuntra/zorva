# Zorva

**An AI notepad for meetings.** Jot rough notes while a meeting runs. Zorva's bot joins Google Meet, Zoom or
Microsoft Teams, records and transcribes the call, then turns your notes plus the transcript into clean,
structured notes you can search, chat with and share.

Zorva is an independent product in the same category as Granola. It shares no code, copy or assets with it.

## Why Zorva

| | Zorva | Typical notepad apps |
|---|---|---|
| Your notes steer the AI | Yes: your jottings are the spine of the result | Often transcript-first |
| Bot joins the call | Meet, Zoom, Teams | Usually local-audio only |
| Speaker labels | Deepgram diarization | Varies |
| Templates | Built-in + your own | Limited |
| Ask across meetings | Yes (chat over a note) | Paid tiers |
| Your data | Your Supabase project, your keys | Vendor cloud |

## Features

- **Notepad web app** (`/app`): autosaving notes, one-click *Enhance*, folders, search, trash/restore.
- **Meeting bot**: Playwright drives Chrome into Meet, Zoom or Teams and records the audio.
- **Browser extension** (`extension/`): Chrome MV3 extension that records Google Meet, Zoom (web), and Teams (web) tab + mic audio without a bot joining the call.
- **Transcription**: Deepgram Nova-3 with speaker diarization and punctuation. Falls back to local
  faster-whisper automatically if Deepgram is unreachable or unconfigured.
- **AI notes**: Gemini produces summaries, decisions, action items and open questions, grounded in the transcript.
- **Templates**: general, 1:1, stand-up, interview, sales call, customer discovery, plus custom templates.
- **Chat**: ask questions about a meeting and get answers tied to what was said.
- **Exports**: Markdown, JSON, ZIP; audio playback.
- **Auth**: email/password with hashed credentials, server-side cookie sessions, and scoped Bearer tokens for extension uploads.

## Browser extension

The Chrome extension (`extension/`) records audio from supported browser meeting tabs (**Google Meet**, **Zoom (web)**, and **Microsoft Teams (web)**) without a bot joining the call. It mixes tab audio (right channel) and your microphone (left channel) into stereo WebM, saves 1-second chunks locally in IndexedDB, uploads parts every ~15 seconds while recording (with full-upload fallback on failure), and triggers the same post-processing pipeline (`app/processing.py`) for transcription and AI notes.

- Setup guide: [extension/README.md](extension/README.md)
- Engineering handover: [docs/extension/HANDOVER.md](docs/extension/HANDOVER.md)

Suggested reading order for a new developer:
1. `extension/` (`manifest.json`, `background.js`, `offscreen.js`, `store.js`, `popup.js`, `options.js`, `content-meet.js`)
2. Upload and extension-token routes in `app/api/routes.py` (and token scoping in `app/api/auth.py`)
3. `app/processing.py` (`run_post_processing` and incoming/audio cleanup)
4. `app/meet/coordinator.py` (bot pipeline delegating post-processing to `app/processing.py`)

## Architecture

```
Browser ──► Vercel (marketing site + React app at /app)
              │  rewrites /meetings /uploads /accounts /folders /chat /templates /system /health
              ▼
        FastAPI backend (one instance: it owns the Chrome bot + audio)
          ├── Supabase Postgres   users, sessions, meetings, folders, templates
          ├── Deepgram            speech-to-text (fallback: faster-whisper)
          ├── Gemini              notes, summaries, chat
          └── data/ volume        audio, transcripts, notes files, incoming upload parts
```

| Layer | Choice |
|---|---|
| API | Python 3.10+, FastAPI, Uvicorn |
| Database | **Supabase Postgres** (SQLite for local dev) |
| Speech-to-text | **Deepgram** Nova-3 (faster-whisper fallback) |
| LLM | Google Gemini |
| Bot | Playwright + Chrome, platform adapters in `app/platforms/` |
| Browser extension | Chrome MV3 (`extension/`), stereo WebM capture + IndexedDB + live chunked upload |
| Web app | React 18 + Vite (`webapp/`, built to `frontend/app/`) |
| Marketing | Static HTML/CSS (`frontend/`) |

## Quick start (local)

```bash
git clone <repo> && cd zorva
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
cp .env.example .env        # add GEMINI_API_KEY (and DEEPGRAM_API_KEY if you have one)
python run.py               # http://localhost:8000
```

Local defaults to SQLite and works without Deepgram (uses Whisper). See [DEV.md](DEV.md) for the web app dev loop.
See [extension/README.md](extension/README.md) to set up the Chrome extension recorder.

## Production setup

### 1. Supabase (database)
1. Create a project at supabase.com.
2. **Connect → Transaction pooler**: copy the Postgres connection string.
3. Set in the backend environment:
   ```
   DB_PROVIDER=supabase
   SUPABASE_DB_URL=postgresql://postgres.<ref>:<password>@<region>.pooler.supabase.com:6543/postgres
   ```
4. Start the backend. It applies [supabase/migrations/](supabase/migrations/) on boot (idempotent). Or run the SQL
   yourself with `supabase db push`.

Security model: every table has **Row Level Security enabled with no policies**, so the public anon key can read
nothing. Only the backend, connecting with the database credential, touches data, and it scopes every query to the
signed-in user. Never put `SUPABASE_DB_URL` or the service-role key in the frontend.

### 2. Deepgram (speech-to-text)
```
STT_PROVIDER=deepgram
DEEPGRAM_API_KEY=...
DEEPGRAM_MODEL=nova-3
```
Transcripts keep `[HH:MM:SS] Speaker N: text` lines and structured JSON. On any Deepgram failure (after 3 retries)
the app logs an error and uses local Whisper, so a meeting is never lost.

### 3. Deploy
Frontend on Vercel, backend on Railway (Docker + a Volume at `/data`; config in `railway.json`). Full steps and the go-live checklist:
[DEPLOY.md](DEPLOY.md).

## Configuration

| Variable | Purpose | Default |
|---|---|---|
| `GEMINI_API_KEY` | Notes, Enhance, chat | required |
| `DB_PROVIDER` | `sqlite` or `supabase` | `sqlite` |
| `SUPABASE_DB_URL` | Postgres connection string | |
| `STT_PROVIDER` | `deepgram` or `whisper` | `deepgram` |
| `DEEPGRAM_API_KEY` / `DEEPGRAM_MODEL` | Deepgram credentials / model | `nova-3` |
| `WHISPER_MODEL` / `WHISPER_DEVICE` | Local fallback | `base` / `auto` |
| `DATA_DIR` | Audio, transcripts, notes | `./data` |
| `BOT_DISPLAY_NAME` | Name the bot shows in calls | `Zorva Notetaker` |
| `EXTENSION_IDS` | Comma-separated Chrome extension IDs allowed to upload | |
| `CORS_ORIGINS` | Allowed origins (set to your domain) | `*` |

Full list in [.env.example](.env.example).

## Project layout

```
app/
  api/            auth, meetings, uploads, notepad (folders, templates, chat) routes
  audio/          capture and processing
  database/       Database class, Postgres adapter (pg.py)
  meet/ zoom/ teams/ platforms/   bot adapters
  processing.py   post-recording pipeline (transcribe -> notes -> summary) and retention cleanup
  summarization/  Gemini notes and summaries
  transcription/  Deepgram + Whisper fallback
extension/        Chrome MV3 extension recorder
docs/extension/   extension handover, privacy policy, and store listing drafts
webapp/           React app source
frontend/         marketing site + built app
supabase/migrations/   production schema
replica/          product recon, architecture, design notes
tests/            pytest suite
```

## Testing

```bash
pytest -q --ignore=tests/test_live_join_and_screenshot.py --ignore=tests/test_live_meet_capture.py
```
The two ignored files join real meetings and need credentials. Current suite: 305 tests passing, SQLite-backed.

## Known limitations (read before launch)

- **Postgres path is unit-tested only.** The SQL dialect translation is tested, but the full API suite has
  not been run against a live Supabase project. Run one end-to-end pass on a staging project first.
- **One backend instance.** The bot and its audio are tied to one machine; do not scale horizontally yet.
- **Linux audio capture is unverified** (Windows WASAPI and macOS BlackHole are the proven paths). See DEPLOY.md.
- Audio, transcripts and notes still live on disk under `DATA_DIR`, not in Supabase Storage. Back that volume up.
- Timestamps are stored as ISO-8601 UTC text, not `timestamptz`.
- Billing, teams/workspaces and mobile apps are not built.

## Roadmap

1. Supabase Storage for audio/transcripts, so the backend can run on a diskless host.
2. Postgres full-text search replacing the in-Python scan.
3. Live (streaming) Deepgram transcription during the call, for real-time notes.
4. Calendar auto-join (Google/Outlook), Stripe billing, workspaces and shared folders.
5. Desktop and mobile clients (browser-tab recording is available via the Chrome extension).

## Legal

Recording requires consent. Announce the bot or extension recording in each meeting and follow local recording laws. Zorva must not
be used to record people without their knowledge.

## License

Proprietary. All rights reserved.
