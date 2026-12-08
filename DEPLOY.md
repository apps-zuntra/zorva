# Deploying Zorva (frontend + backend)

Two parts: a **static frontend** (Vercel) and a **FastAPI backend** (a host that runs a long-lived process).
Nothing here has been run on a real server yet: treat the Docker files as a starting point and verify.

## 0. Architecture in one picture
```
Browser -> Vercel (frontend/: marketing pages + built web app at /app)
              |  rewrites /meetings /accounts /system /folders /chat /templates /health
              v
          Backend host (FastAPI + Playwright bot + data/ disk) --> Supabase Postgres, Deepgram, Gemini
```
Same-origin through Vercel rewrites means session cookies work without CORS gymnastics.

## 1. Frontend (Vercel)
1. Import the repo in Vercel. **Root Directory = `frontend`**. No build command, no framework (static).
2. In `frontend/vercel.json` replace every `https://YOUR-BACKEND-HOST` with the backend's public HTTPS URL.
   (Routes covered: `/meetings`, `/accounts`, `/system`, `/health`, `/folders`, `/chat`, `/templates`.)
3. `frontend/app/` is the built React app and is committed. After UI changes rebuild it:
   `cd webapp && npm install && npm run build` then commit `frontend/app/`.
4. Add the custom domain in Vercel.

## 2. Backend
Requirements: Python 3.10+, Playwright Chromium, a **persistent disk** mounted at `data/`, HTTPS in front.

Env vars (see `.env.example`): `GEMINI_API_KEY` (required for Enhance/Ask), `DATA_DIR`, `DATABASE_URL`,
`CHROME_USER_DATA_DIR`, `BOT_DISPLAY_NAME`, `WHISPER_MODEL`.

### Option A: Docker on a VPS / Fly.io / Render (disk) (included `Dockerfile`)
```
docker build -t zorva .
docker run -d --name zorva -p 8000:8000 -v zorva-data:/data \
  -e GEMINI_API_KEY=... zorva
```
The image runs the app under `xvfb` (the bot opens a real Chrome window) and creates a PulseAudio virtual sink
as the recording source.

### Option B: a Windows VM (matches the audio path that already exists in the code)
Use `run.ps1`. Windows WASAPI loopback is what the code was built around.

### Option C: Railway (recommended for the backend)
`railway.json` + `Dockerfile` are Railway-ready (Docker build, `/health` check, one replica, `$PORT` honoured).
1. Railway > New Project > Deploy from GitHub repo > `apps-zuntra/zorva`, branch `main` (or the feature branch).
2. Service > **Volumes** > add one mounted at `/data` (audio, transcripts, notes, browser profile).
3. Service > **Variables**:
   ```
   DB_PROVIDER=supabase
   SUPABASE_DB_URL=postgresql://postgres.<ref>:<pw>@<region>.pooler.supabase.com:6543/postgres
   STT_PROVIDER=deepgram
   DEEPGRAM_API_KEY=...
   GEMINI_API_KEY=...
   CORS_ORIGINS=https://<your-vercel-domain>
   DEBUG=false
   ```
   (`DATA_DIR=/data` and `CHROME_USER_DATA_DIR=/data/browser_profile` are already set in the image.)
4. Service > Settings > Networking > **Generate Domain**, then put that URL into `frontend/vercel.json`
   in place of `YOUR-BACKEND-HOST`.
5. Keep **one replica** (the bot is tied to one machine). Check `https://<domain>/health` returns `database: true`.
Caveats: Railway containers have no real audio device. The PulseAudio virtual sink is unverified there, so test one
real meeting before launch. The first Google sign-in for the bot account also needs a signed-in profile copied into
`/data/browser_profile` (no VNC on Railway).

### Known risk: audio capture on Linux (verify first!)
`app/audio/capture.py` supports Windows loopback and macOS (BlackHole). On Linux it falls back to the default
input via PyAudio. The Dockerfile sets a PulseAudio null sink monitor as the default source, but **nobody has
verified that the bot's Chrome audio actually lands in it**. Test one real meeting before launch. If it does
not work, use Option B or rework capture.

Other runtime notes:
- Google Meet needs a one-time Google sign-in for the bot account. The "Sign in to Google" button opens Chrome
  **on the server**: do it once via a remote desktop / VNC session on the host, or copy a signed-in profile into
  `data/browser_profile`.
- Whisper uses CPU by default; set `WHISPER_DEVICE` for GPU hosts.
- Tighten CORS in `app/main.py` (currently `allow_origins=["*"]` with credentials) to your real domain.

## 3. Database: Supabase Postgres
Set `DB_PROVIDER=supabase` and `SUPABASE_DB_URL` (transaction pooler string, port 6543). On boot the app applies
`supabase/migrations/*.sql`. RLS is enabled with no policies: only the backend's database credential can read data.
Supabase handles backups (daily; enable PITR on paid plans). The `data/` volume (audio, transcripts, notes) is **not**
in Supabase: mount a persistent disk and back it up. SQLite remains the default for local dev only.
Before launch, run the API against a staging Supabase project once; the Postgres path is not covered by CI.

## 3b. Speech-to-text: Deepgram
Set `STT_PROVIDER=deepgram` and `DEEPGRAM_API_KEY`. Failures fall back to local Whisper (keep `WHISPER_MODEL` set
and the model downloadable, or accept no fallback on a slim image).

## 4. Go-live checklist
- [ ] Backend reachable at an HTTPS URL; `GET /health` returns `{"status":"ok"}`
- [ ] `vercel.json` rewrites point at it; login works on the real domain (cookies)
- [ ] `GEMINI_API_KEY` set; Enhance and Ask work
- [ ] One real meeting recorded and transcribed end to end (Meet, Zoom and Teams)
- [ ] `DB_PROVIDER=supabase` set; `/health` shows `database: true`; fresh Supabase project (no test data)
- [ ] `DEEPGRAM_API_KEY` set; a test meeting transcript shows `Speaker N:` labels
- [ ] Backups scheduled; CORS tightened; privacy/FAQ wording approved
