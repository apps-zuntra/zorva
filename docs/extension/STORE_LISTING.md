# Zorva Recorder — Chrome Web Store Listing (Draft)

## Short Description (Summary)

Record Google Meet, Zoom (web), and Microsoft Teams (web) audio from Chrome and send it to Zorva for transcripts and AI meeting notes.

## Detailed Description

**Zorva Recorder** lets you capture meeting audio directly from your browser tab—no meeting bot joining the call—and send it to your Zorva workspace for transcription, structured notes, and executive summaries.

### Key Features

- **Browser-native recording:** Captures both the meeting tab audio (other participants) and your microphone (your voice) on separate stereo channels for clearer speaker attribution.
- **Supported web meetings:** Works on **Google Meet** (`meet.google.com`), **Zoom (web)** (`*.zoom.us`), and **Microsoft Teams (web)** (`teams.microsoft.com`, `teams.live.com`, `teams.cloud.microsoft`).
- **Consent-first workflow:** Requires confirming you have notified participants before recording can start, and includes a one-click chat notice message you can paste into the meeting chat.
- **Reliable local-first upload:** Buffers and uploads audio parts every 15 seconds while recording, while keeping a full local backup in IndexedDB until the server confirms receipt—automatically falling back to a full upload or manual retry if your connection drops.
- **One-click setup:** Click **Connect extension** in Zorva Settings to pair the extension with a scoped upload-only token (or paste a token manually in Extension options).

> **Note:** Desktop meeting apps (Zoom/Teams desktop clients) are not captured; join meetings in your Chrome tab.

---

## Permission Justifications (Chrome Web Store Review)

- **`tabCapture`**: Required to capture the audio stream of the active browser meeting tab when the user clicks **Start recording**.
- **`offscreen`**: Required by Manifest V3 to run `MediaRecorder` and Web Audio mixing (`AudioContext`) in an offscreen document so recording and uploading continue uninterrupted after the popup closes.
- **`storage`**: Required to store the user's Zorva backend URL, upload token, and transient recording state across the popup, service worker, and offscreen document.
- **`activeTab`**: Required to inspect the current tab's URL and title when the user clicks the extension icon, ensuring recording only starts on supported meeting pages.
- **`alarms`**: Required to schedule background upload retries (`zorva-retry`) when a network error occurs and to verify Google Meet call-state detection health (`zorva-probe`).
- **`host_permissions`**:
  - `http://localhost:8000/*`, `http://127.0.0.1:8000/*`: Allows the extension to upload recordings and check token status against a local Zorva server.
  - `https://meet.google.com/*`: Required for the Google Meet call-state content script (`content-meet.js`) so recordings stop automatically when the user leaves or the call ends.
  - `https://*.zoom.us/*`, `https://teams.microsoft.com/*`, `https://teams.live.com/*`, `https://teams.cloud.microsoft/*`: Required to recognize and capture audio from Zoom (web) and Microsoft Teams (web) tabs.
- **`optional_host_permissions` (`https://*/*`)**: Requested at runtime via `chrome.permissions.request` only when the user enters a custom hosted Zorva server URL in Extension options.
- **`externally_connectable` (`http://localhost:8000/*`, `http://127.0.0.1:8000/*`)**: Allows the Zorva web app's **Connect extension** button in Settings to send a scoped upload token directly to the extension without requiring manual copy-paste.
