# Zorva: Developer Getting Started

Notes for whoever picks up development. Verified on macOS (Apple Silicon) on 2026-12-02.

## Requirements
- **Python 3.10+** (3.12 recommended). The system Python on macOS is 3.9 and will NOT work:
  `playwright==1.63.0` and current FastAPI need 3.10+.
- Node.js, only if you change the React app in `webapp/`.

## Run locally

### 1. Create a virtual environment
Easiest way is [uv](https://docs.astral.sh/uv/), which downloads Python for you:
```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
uv venv --python 3.12 ~/.venvs/zorva
uv pip install --python ~/.venvs/zorva/bin/python -r requirements.txt
```

**Do not create the venv inside the project folder if the project lives on an ExFAT/FAT drive.**
macOS writes `._*` sidecar files there, and Python crashes with a `UnicodeDecodeError`
while reading `.pth` files. Keep the venv on the internal disk (as above).
Because of this, `run.sh`, `run.ps1` and `run.bat` (which expect `.venv/` in the project) will not work on such a drive.

### 2. Configure
```bash
cp .env.example .env
```
Set `GEMINI_API_KEY` (needed for Enhance / Ask / Chat). Everything else has defaults.

### 3. Start the server
```bash
~/.venvs/zorva/bin/python run.py
```
- Web app (React notepad): http://127.0.0.1:8000/app/
- Marketing site: http://127.0.0.1:8000/
- Health check: http://127.0.0.1:8000/health
- `/meetings`, `/folders`, `/templates` return **401 until you sign in**. This is expected.

Stop it with `pkill -f run.py`.

## Frontend
- Marketing pages are static files in `frontend/`.
- The web app source is in `webapp/`; the built output is committed in `frontend/app/`.
  After UI changes: `cd webapp && npm install && npm run build`, then commit `frontend/app/`.

## Tests
```bash
~/.venvs/zorva/bin/python -m pytest
```

## Known issues / TODO
- **Dockerfile is untested.** It has never been run on a real host. It also uses the Playwright
  **v1.60.0** base image while `requirements.txt` pins **playwright 1.63.0**; pip upgrades the library
  inside the image and the bundled browsers may not match. Align the two before relying on it.
- **Linux audio capture is unverified** (see `DEPLOY.md`).
- **`frontend/vercel.json`** still contains `https://YOUR-BACKEND-HOST` placeholders, and its latest
  route additions (`/folders`, `/chat`, `/templates`) are uncommitted.
- **CORS** in `app/main.py` is `allow_origins=["*"]` with credentials; tighten before launch.

See `DEPLOY.md` for deployment.
