# AI Meeting Bot

An AI-powered meeting assistant built with Python, FastAPI, Playwright, Faster-Whisper, and Google Gemini. It automates meeting participation, captures system audio, transcribes conversations, and generates structured meeting notes and summaries.

## Features

- Browser automation using Playwright.
- Automated meeting joining and meeting monitoring.
- Windows WASAPI loopback audio capture using PyAudioWPatch.
- Audio processing, normalization, and resampling using NumPy and SciPy.
- Speech-to-text transcription using Faster-Whisper.
- AI-generated meeting notes and summaries using Google Gemini.
- Evidence-based extraction of discussion points, decisions, action items, next steps, and open questions.
- SQLite database for meeting records.
- Web dashboard for viewing meeting transcripts, notes, summaries, and audio.
- Audio playback and Markdown, JSON, and ZIP exports.
- Meeting history and reprocessing capabilities.

## Technology Stack

| Component | Technology |
|---|---|
| Backend | Python, FastAPI |
| ASGI Server | Uvicorn |
| Browser Automation | Playwright |
| Audio Capture | PyAudioWPatch, Windows WASAPI |
| Audio Processing | NumPy, SciPy |
| Speech Recognition | Faster-Whisper |
| AI Summarization | Google Gemini API |
| Database | SQLite |
| Frontend | HTML, CSS, JavaScript |
| Testing | Pytest |

## Project Structure

```text
ai-meeting-bot/
├── app/
│   ├── api/
│   │   ├── auth.py
│   │   └── routes.py
│   ├── audio/
│   │   ├── base.py
│   │   ├── capture.py
│   │   └── processor.py
│   ├── database/
│   │   ├── database.py
│   │   └── models.py
│   ├── meet/
│   │   ├── browser.py
│   │   ├── coordinator.py
│   │   ├── joiner.py
│   │   └── monitor.py
│   ├── platforms/
│   ├── teams/
│   ├── zoom/
│   ├── summarization/
│   │   ├── base.py
│   │   ├── evidence.py
│   │   ├── gemini_service.py
│   │   └── ollama_service.py
│   ├── transcription/
│   │   └── whisper_service.py
│   ├── config.py
│   └── main.py
├── frontend/
├── tests/
├── requirements.txt
├── run.py
├── run.bat
├── run.ps1
└── README.md
```

## Prerequisites

- Windows (WASAPI loopback) or macOS (optional [BlackHole](https://existential.audio/blackhole/) + `brew install portaudio && pip install pyaudio` for system audio loopback; falls back to mock capture otherwise).
- Python 3.10 or later.
- Google Gemini API key.
- Google Chrome.
- Internet connection for Gemini API access and browser automation.

## Installation

### 1. Clone the repository

```bash
git clone <YOUR_GITHUB_REPOSITORY_URL>
cd zorva
```

### 2. Create and activate a virtual environment

**macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 3. Install dependencies

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Install Playwright browser dependencies

```bash
playwright install chromium
```

### 5. Configure environment variables

Create a `.env` file in the project root.

```env
GEMINI_API_KEY=your_gemini_api_key
GEMINI_MODEL=gemini-3.5-flash
```

Keep your API key private. Never commit your `.env` file to GitHub.

## Running the Application

**macOS / Linux:**
```bash
./run.sh
```

**Windows (PowerShell):**
```powershell
.\run.ps1
```

Or run directly with your virtual environment's Python (`python run.py`).

Open the application in your browser:

```text
http://127.0.0.1:8000
```

## How It Works

1. Submit a meeting link through the application.
2. Playwright launches the browser and handles meeting entry.
3. The application captures system audio using Windows WASAPI loopback.
4. Audio is processed and prepared for transcription.
5. Faster-Whisper converts the recorded audio into a timestamped transcript.
6. Google Gemini extracts and validates relevant meeting evidence.
7. The application generates structured meeting notes and a summary.
8. Results are stored and displayed in the dashboard.

## AI Summarization

The active summarization implementation uses Google Gemini through the `google-genai` package.

The `ollama_service.py` module is retained as a compatibility wrapper for existing imports. The actual Gemini implementation is in `gemini_service.py`.

A valid `GEMINI_API_KEY` is required for real Gemini API inference.

## Testing

Run the test suite:

```powershell
python -m pytest tests/
```

The project currently has 199 tests collected. This is a collection count, not a claim that all 199 tests have passed.

## Data and Configuration

Application data is stored locally under the `data/` directory, including meeting records, audio recordings, transcripts, notes, summaries, browser profiles, and the SQLite database.

Environment variables and local data should not be committed to the repository.

## License

No license has been specified yet.