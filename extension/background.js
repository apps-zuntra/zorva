// Service worker: coordinates start/stop, lifecycle triggers and retries. It does NOT record audio itself.
importScripts('store.js');
const DEBUG_DOWNLOAD = false; // Phase 1e: upload for real. If set to true again, add the "downloads" permission back to manifest.json.
const MEET_DETECTION = true;
const RETRY_ALARM = 'zorva-retry';
const PROBE_ALARM = 'zorva-probe';
const ALLOWED_CONNECT_ORIGINS = ['http://localhost:8000', 'http://127.0.0.1:8000'];
const END_STATES = ['left', 'ended', 'removed', 'denied'];
const REASON_TEXT = {
  manual: 'Stopped.',
  left: 'You left the meeting.',
  ended: 'The meeting ended.',
  removed: 'You were removed from the meeting.',
  denied: 'Access to the meeting was denied.',
  'denied-before-join': 'You were not admitted. Nothing was uploaded.',
  'tab-closed': 'The tab was closed.',
  'tab-navigated': 'The tab was reloaded or navigated away.',
  'left-meet': 'The tab left the meeting website.',
  'capture-stopped': 'Chrome stopped the capture.',
  'capture-error': 'Chrome reported a capture error.',
};

const getSession = () => chrome.storage.session.get(['recording', 'tabId', 'platform', 'joined', 'meetState', 'stopReason']);

function platformOfUrl(url) {
  try {
    const h = new URL(url).hostname;
    if (h === 'meet.google.com') return 'meet';
    if (h === 'zoom.us' || h.endsWith('.zoom.us')) return 'zoom';
    if (h === 'teams.microsoft.com' || h === 'teams.live.com' || h === 'teams.cloud.microsoft') return 'teams';
    return null;
  } catch (e) {
    return null;
  }
}

async function getConfig() {
  const c = await chrome.storage.local.get(['backendUrl', 'token']);
  return { backendUrl: (c.backendUrl || 'http://localhost:8000').replace(/\/$/, ''), token: c.token || '' };
}

async function ensureOffscreen() {
  const ctx = await chrome.runtime.getContexts({ contextTypes: ['OFFSCREEN_DOCUMENT'] });
  if (ctx.length === 0) {
    await chrome.offscreen.createDocument({
      url: 'offscreen.html',
      reasons: ['USER_MEDIA'],
      justification: 'Record meeting tab audio and microphone',
    });
  }
}

async function startRecording(tab, title) {
  const { backendUrl, token } = await getConfig();
  if (!DEBUG_DOWNLOAD && !token) throw new Error('No token yet. Open the extension options and paste your token.');
  await ensureOffscreen();
  const streamId = await chrome.tabCapture.getMediaStreamId({ targetTabId: tab.id });
  await chrome.runtime.sendMessage({
    target: 'offscreen', type: 'start', streamId,
    tab: { url: tab.url, title: tab.title }, title, backendUrl, token, debugDownload: DEBUG_DOWNLOAD,
  });
  const platform = platformOfUrl(tab.url);
  await chrome.storage.session.set({
    recording: true, tabId: tab.id, platform, joined: false, meetState: 'unknown',
    probed: false, warning: '', stopReason: '', lastResult: '',
  });
  await chrome.action.setBadgeText({ text: 'REC' });
  if (MEET_DETECTION && platform === 'meet') {
    chrome.alarms.create(PROBE_ALARM, { delayInMinutes: 0.5 });
    chrome.tabs.sendMessage(tab.id, { type: 'report-state' }).catch(() => {});
  }
}

// The one path for every way a recording ends. Safe to call twice: the second call does nothing.
async function stopRecording(reason, discard = false) {
  const st = await getSession();
  if (!st.recording || st.stopReason) return;
  await chrome.storage.session.set({ stopReason: reason });
  await chrome.action.setBadgeText({ text: '...' });
  await chrome.runtime.sendMessage({ target: 'offscreen', type: 'stop', discard });
}

// A state reported by content-meet.js. Nothing here reads or counts other participants.
async function onMeetState(tabId, state) {
  const st = await getSession();
  if (!st.recording || st.tabId !== tabId) return; // ignore any tab we are not recording
  await chrome.storage.session.set({ meetState: state });
  if (state === 'in_call') {
    await chrome.storage.session.set({ joined: true });
    await chrome.action.setBadgeText({ text: 'REC' });
    return;
  }
  if (state === 'denied' && !st.joined) return stopRecording('denied-before-join', true); // never admitted: discard
  if (END_STATES.includes(state)) return stopRecording(state);
}

async function retryPending(includeFailed = false) {
  const { backendUrl, token } = await getConfig();
  if (!token || DEBUG_DOWNLOAD) return;
  const st = await getSession();
  if (st.recording) return; // never during a live recording
  const recs = await ZorvaStore.listRecordings();
  const todo = includeFailed ? recs : recs.filter((r) => r.status !== 'failed');
  if (todo.length === 0) return; // nothing waiting
  await ensureOffscreen();
  await chrome.runtime.sendMessage({ target: 'offscreen', type: 'retry-pending', backendUrl, token, includeFailed });
}

// ---- Chrome-native lifecycle triggers (no knowledge of Meet) ----
chrome.tabs.onRemoved.addListener(async (tabId) => {
  const st = await getSession();
  if (st.recording && st.tabId === tabId) await stopRecording('tab-closed');
});

chrome.tabs.onUpdated.addListener(async (tabId, change) => {
  const st = await getSession();
  if (!st.recording || st.tabId !== tabId) return;
  if (change.status === 'loading') await stopRecording('tab-navigated'); // reload or leaving the page
  else if (change.url && platformOfUrl(change.url) !== st.platform) await stopRecording('left-meet');
});

chrome.tabCapture.onStatusChanged.addListener(async (info) => {
  const st = await getSession();
  if (st.recording && st.tabId === info.tabId && (info.status === 'stopped' || info.status === 'error')) {
    await stopRecording('capture-' + info.status);
  }
});

// ---- Alarms: upload retry, and the detector health check ----
chrome.alarms.get(RETRY_ALARM).then((a) => { if (!a) chrome.alarms.create(RETRY_ALARM, { periodInMinutes: 5 }); });
chrome.alarms.onAlarm.addListener(async (a) => {
  if (a.name === RETRY_ALARM) await retryPending();
  if (a.name === PROBE_ALARM) {
    const st = await getSession();
    if (st.recording && st.meetState === 'unknown') { // the content script saw nothing it recognises
      await chrome.storage.session.set({ probed: true });
      await chrome.action.setBadgeText({ text: '?' });
    }
  }
});

chrome.runtime.onStartup.addListener(retryPending);

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg.target !== 'background') return;
  (async () => {
    try {
      if (msg.type === 'start') {
        await startRecording(msg.tab, msg.title);
      } else if (msg.type === 'stop') {
        await stopRecording('manual'); // the manual fallback, always works
      } else if (msg.type === 'meet-state') {
        if (sender.tab) await onMeetState(sender.tab.id, msg.state);
      } else if (msg.type === 'mic-lost') {
        await chrome.storage.session.set({ warning: 'The microphone was disconnected. Only the meeting audio is being recorded.' });
      } else if (msg.type === 'retry') {
        await retryPending(true);
      } else if (msg.type === 'download') {
        await chrome.downloads.download({ url: msg.url, filename: 'zorva-test.webm' });
      } else if (msg.type === 'retry-finished') {
        const st = await chrome.storage.session.get('recording');
        if (!st.recording) {
          await chrome.action.setBadgeText({ text: msg.ok ? '' : '!' });
          if (msg.ok) await chrome.storage.session.set({ lastResult: 'Saved recordings were uploaded.' });
        }
      } else if (msg.type === 'finished') {
        const st = await chrome.storage.session.get('stopReason');
        const why = REASON_TEXT[st.stopReason] || '';
        let text;
        if (msg.error === 'discarded') text = why;
        else if (msg.ok) text = `${why} Uploaded. Notes are being generated.`.trim();
        else if (msg.permanent) text = `${why} ${msg.error} Your recording is kept in this browser, but Zorva will not retry it by itself. Open the popup and press Retry upload after fixing the problem.`.trim();
        else text = `${why} ${msg.error} Your recording is saved in the browser and will be retried.`.trim();
        await chrome.storage.session.set({ recording: false, lastResult: text, stopReason: '', warning: '' });
        await chrome.action.setBadgeText({ text: msg.ok ? '' : '!' });
        if (!msg.busy) {
          try { await chrome.offscreen.closeDocument(); } catch (e) { /* already closed */ }
        }
      }
      sendResponse({ ok: true });
    } catch (e) {
      await chrome.storage.session.set({ recording: false, lastResult: String(e.message || e), stopReason: '' });
      await chrome.action.setBadgeText({ text: '!' });
      sendResponse({ ok: false, error: String(e.message || e) });
    }
  })();
  return true; // keeps the message channel open for the async reply
});

chrome.runtime.onMessageExternal.addListener((msg, sender, sendResponse) => {
  if (!msg || msg.type !== 'zorva-connect') return;
  (async () => {
    try {
      if (!ALLOWED_CONNECT_ORIGINS.includes(sender.origin)) {
        return sendResponse({ ok: false, error: 'Origin is not allowed.' });
      }
      if (typeof msg.token !== 'string' || !msg.token.trim()) {
        return sendResponse({ ok: false, error: 'Missing extension token.' });
      }
      const st = await getSession();
      if (st.recording) {
        return sendResponse({ ok: false, error: 'Cannot connect while a recording is in progress.' });
      }
      await chrome.storage.local.set({ backendUrl: sender.origin, token: msg.token.trim() });
      sendResponse({ ok: true });
    } catch (e) {
      sendResponse({ ok: false, error: String(e.message || e) });
    }
  })();
  return true;
});
