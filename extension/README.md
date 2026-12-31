# Zorva Recorder Chrome Extension — Setup Guide (Windows / PowerShell)

Record Google Meet, Zoom (web), and Microsoft Teams (web) directly from Chrome and send the audio to your Zorva backend for transcription and notes.

## 1. Backend setup

1. Make sure **ffmpeg** is installed and available on your `PATH` (check with `ffmpeg -version`).
2. Copy `.env.example` to `.env` if you have not already, and set your keys (such as `GEMINI_API_KEY` and `DEEPGRAM_API_KEY`).
3. Add your Chrome extension ID to `.env` (get the ID in section 2 below, then restart the backend):
   ```env
   EXTENSION_IDS=<your-chrome-extension-id>
   ```
   Multiple IDs can be comma-separated.
4. Start the backend from the repo root in PowerShell:
   ```powershell
   .venv\Scripts\python.exe run.py
   ```
   By default it listens on `http://localhost:8000`.

## 2. Load the extension in Chrome

1. Open `chrome://extensions` in Chrome.
2. Turn on **Developer mode** (top-right toggle).
3. Click **Load unpacked** and select the `extension\` folder inside this repository.
4. Copy the extension's **ID** shown on the card, add it to `EXTENSION_IDS` in `.env`, and restart `.venv\Scripts\python.exe run.py`.

## 3. Connect the extension

1. Open the Zorva web app (e.g. `http://localhost:8000/app`) and sign in.
2. Go to **Settings** (`/settings`).
3. In the **Browser extension** card, click **Connect extension**. Zorva generates a token and sends it directly to the extension (storing the backend URL and token without displaying the token).
4. If automatic connection fails (or you prefer manual setup), click **Generate extension token** (or copy the fallback token shown) and paste it into **Extension options** as described below.
   - **Hosted server note**: `externally_connectable` in `extension/manifest.json` and `ALLOWED_CONNECT_ORIGINS` in `extension/background.js` only allow `http://localhost:8000` and `http://127.0.0.1:8000` by default. For a hosted server, add its origin to both `extension/manifest.json` (`externally_connectable.matches` and `host_permissions`) and `ALLOWED_CONNECT_ORIGINS` in `extension/background.js`.

## 4. Configure extension options

1. In `chrome://extensions`, click **Details** -> **Extension options** on **Zorva Recorder** (or right-click the extension icon -> **Options**).
2. Set **Backend URL** (default: `http://localhost:8000`; for a hosted server, Chrome will ask for origin permission when you save).
3. Paste your token into **Extension token**.
4. Click **Save** (shows `Saved.`).
5. Click **Test connection** (shows `Connected.` if the backend URL and token are good; it does **not** check `EXTENSION_IDS`—a wrong ID shows up as an `HTTP 403` when uploading).
6. Click **Grant microphone** and allow microphone access when Chrome prompts (shows `Microphone allowed.`).

## 5. Consent, recording, and stopping

1. Open a supported meeting tab in Chrome and pin/click the **Zorva Recorder** toolbar icon.
2. **(Optional)** Enter a **Meeting title (optional)**.
3. **(Optional)** Click **Copy a message for the meeting chat** and paste it into the meeting chat to notify participants.
4. Check **I have told everyone in this meeting that it is being recorded.** (required before **Start recording** enables).
5. Wear headphones so your microphone does not pick up meeting speakers.
6. Click **Start recording**.
7. To stop manually, open the popup and click **Stop and send to Zorva** (closing or reloading the tab, or navigating off the meeting site, also stops and uploads).
8. If an upload fails, the recording stays saved locally in the browser; open the popup and click **Retry upload** once the issue is resolved.

## Supported sites

- **Google Meet** (`meet.google.com`): Supported. Automatically detects when you leave, are removed, are denied, or the call ends.
- **Zoom (web)** (`*.zoom.us`): Supported in the browser (**untested**). Join in the browser, not the desktop app.
- **Microsoft Teams (web)** (`teams.microsoft.com`, `teams.live.com`, `teams.cloud.microsoft`): Supported in the browser (**untested**). Join in the browser, not the desktop app.

## Known limits

- **Zoom (web) and Teams (web) are untested** and do **not** have automatic end-of-call detection—press **Stop and send to Zorva** when the meeting ends (or close/reload the tab).
- **Desktop apps are not captured**: joining via the Zoom or Teams desktop app leaves only a silent browser tab; you must join inside the Chrome tab.
- **Google Meet auto-detection is English-only**: if Meet is in another language (or the UI is unrecognized for 30 seconds), the badge shows `?` and you must press **Stop and send to Zorva** manually.
- **Reloading or navigating away** from the meeting tab immediately stops the recording and uploads what was captured so far.
