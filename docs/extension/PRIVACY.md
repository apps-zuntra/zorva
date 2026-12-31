# Zorva Recorder — Privacy Policy (Draft)

> **TODO:** Add organization name, website URL, and privacy/support contact email before publishing to the Chrome Web Store.

## 1. What Is Recorded

Zorva Recorder only records audio when you explicitly open the extension popup, confirm participant notice, and click **Start recording**.

- **Audio captured:** Stereo WebM (`audio/webm;codecs=opus` at 96 kbps) combining the active meeting tab's audio (right channel) and your microphone audio (left channel).
- **What is not captured:** No video, screenshots, screen shares, or participant rosters are recorded.
- **Google Meet call-state detection:** On `meet.google.com`, `content-meet.js` checks visible UI controls and status phrases locally in your tab (such as whether you are in the call, waiting in the lobby, or have left) solely to stop recording automatically when the call ends. That page text is not stored or transmitted.

## 2. Participant Consent

Before **Start recording** is enabled, you must check **"I have told everyone in this meeting that it is being recorded."** The popup also provides a **Copy a message for the meeting chat** button so you can notify participants in chat.

## 3. Browser Storage and Live Upload

- **Extension settings (`chrome.storage.local`):** Stores your configured Zorva server URL (`backendUrl`) and your extension upload token (`token`).
- **Session UI state (`chrome.storage.session`):** Stores temporary state while a recording is active (recording flag, tab ID, platform name, join state, and last upload result). Cleared when the browser session ends or recording finishes.
- **Local audio backup (`IndexedDB` — `zorva-recorder`):** While recording, 1-second audio chunks are saved locally in IndexedDB (`recordings` and `chunks` stores) so a network interruption or browser hiccup does not lose your recording.
- **Live upload while recording:** Unless disabled or offline, buffered audio parts are uploaded roughly every 15 seconds to your Zorva server (`POST /uploads/{upload_id}/parts/{n}`). When you stop recording, the remaining tail is sent and assembled via `POST /meetings/{id}/upload-complete`. If live upload fails at any point, the extension falls back to uploading the full recording from IndexedDB (`POST /meetings/{id}/upload-audio`).
- **Local cleanup:** As soon as the server confirms receipt with HTTP 202, the local recording and its chunks are deleted from IndexedDB. If you were denied entry to a Google Meet call before joining, local chunks are discarded and `DELETE /uploads/{upload_id}` is called so no audio is kept.

## 4. Where Audio and Transcripts Are Sent

1. **Your Zorva Server:** Audio is uploaded over HTTPS/HTTP directly to the Zorva backend URL you connected or configured.
2. **Speech-to-Text (Deepgram or local Whisper):** Depending on your Zorva server configuration (`STT_PROVIDER`), the server sends the audio to **Deepgram** for transcription or processes it locally using **Whisper**.
3. **AI Notes & Summary (Gemini):** The resulting transcript text is sent to **Google Gemini** (`GEMINI_API_KEY`) to generate meeting notes and an executive summary.

## 5. Data Retention and Deletion

- **Incomplete live uploads:** Temporary `incoming/<user_id>/<upload_id>` part folders on the server are automatically deleted at server startup once they are older than 2 days.
- **Server audio retention:** Completed meeting audio on the server is retained according to the server's `AUDIO_RETENTION_DAYS` setting (default `0`, meaning kept until deleted).
- **Extension token lifetime & scope:** Extension tokens expire after 30 days and are restricted to `GET /system/auth-status`, `POST /meetings`, `POST /meetings/{id}/upload-audio`, `POST /meetings/{id}/upload-complete`, `POST /uploads/{upload_id}/parts/{n}`, and `DELETE /uploads/{upload_id}`. They cannot read notes, transcripts, or account settings.
- **Deleting your data:** You can delete a meeting's audio (`DELETE /meetings/{id}/audio`), move meetings to Trash or permanently delete them in the Zorva web app, and revoke all extension tokens at any time under **Settings -> Revoke extension access**. Uninstalling the extension removes all local IndexedDB and `chrome.storage` data.

## 6. Permissions Used

- **`tabCapture`:** Captures audio from the active meeting tab after you click **Start recording**.
- **`offscreen`:** Runs `offscreen.html`/`offscreen.js` to mix tab and microphone audio with `MediaRecorder` and upload recordings reliably even after the popup closes.
- **`storage`:** Saves `backendUrl`, `token`, and transient recording session state.
- **`activeTab`:** Reads the active tab's URL and title when you open the popup to verify it is a supported meeting site and prefill the meeting title.
- **`alarms`:** Schedules periodic retries for pending uploads and checks Google Meet detection health.
- **Host permissions (`localhost:8000`, `127.0.0.1:8000`, `meet.google.com`, `*.zoom.us`, `teams.microsoft.com`, `teams.live.com`, `teams.cloud.microsoft`):** Allows uploading to the local Zorva server and recognizing/capturing supported browser meeting tabs.
- **Optional host permissions (`https://*/*`):** Requested only if you configure a hosted Zorva server URL in Extension options.
- **`externally_connectable` (`http://localhost:8000/*`, `http://127.0.0.1:8000/*`):** Allows the Zorva web app's **Connect extension** button in Settings to send your upload token directly to the extension.

## 7. Contact

**TODO:** Insert privacy contact email, support URL, and legal entity details.
