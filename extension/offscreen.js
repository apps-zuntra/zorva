// Hidden page: records, saves each second to IndexedDB, uploads, retries.
let recorder = null;
let audioCtx = null;
let recId = null;
let seq = 0;
let cfg = null;
let stopping = false;
let retrying = false;
let discardOnStop = false; // set when the user was never admitted: delete, do not upload
let writes = Promise.resolve(); // keeps chunk writes in order
let liveEnabled = false;
let liveParts = 0;
let liveBytes = 0;
let liveBuf = [];
let liveBufBytes = 0;
let liveLastFlush = 0;
let liveChain = Promise.resolve();
const LIVE_PART_INTERVAL_MS = 15000;
const openStreams = [];
const PERMANENT_STATUS = [400, 401, 403, 413, 415, 422];

function formatUploadError(prefix, status, body = '') {
  if (status === 401 || status === 403) {
    return `${prefix} (HTTP ${status}): Your session or token is invalid or expired. Reconnect or generate a new token in Settings.`;
  }
  return body ? `${prefix} (HTTP ${status}): ${body}` : `${prefix} (HTTP ${status})`;
}

chrome.runtime.onMessage.addListener((msg) => {
  if (msg.target !== 'offscreen') return;
  if (msg.type === 'start') start(msg).catch((e) => fail(String(e.message || e)));
  if (msg.type === 'stop') stopRecording(!!msg.discard);
  if (msg.type === 'retry-pending') retryPending(msg.backendUrl, msg.token, !!msg.includeFailed);
});

function mono(ctx) { // forces a one-channel signal before it goes to one side
  const g = ctx.createGain();
  g.channelCount = 1;
  g.channelCountMode = 'explicit';
  return g;
}

async function start(msg) {
  cfg = msg;
  seq = 0;
  stopping = false;
  discardOnStop = false;
  writes = Promise.resolve();
  liveEnabled = !msg.debugDownload && !!msg.token && !!msg.backendUrl;
  liveParts = 0;
  liveBytes = 0;
  liveBuf = [];
  liveBufBytes = 0;
  liveLastFlush = Date.now();
  liveChain = Promise.resolve();
  recId = 'rec-' + Date.now();
  await ZorvaStore.putRecording({
    id: recId, status: 'recording', createdAt: Date.now(),
    meetUrl: msg.tab.url, title: msg.title || msg.tab.title || 'Meeting', meetingId: null,
  });
  const tabStream = await navigator.mediaDevices.getUserMedia({
    audio: { mandatory: { chromeMediaSource: 'tab', chromeMediaSourceId: msg.streamId } },
    video: false,
  });
  openStreams.push(tabStream);
  tabStream.getAudioTracks()[0].onended = () => stopRecording(false); // the tab was closed
  audioCtx = new AudioContext();
  const merger = audioCtx.createChannelMerger(2);
  const dest = audioCtx.createMediaStreamDestination();
  dest.channelCount = 2;
  merger.connect(dest);
  const tabSrc = audioCtx.createMediaStreamSource(tabStream);
  tabSrc.connect(audioCtx.destination); // the user keeps hearing the meeting
  const tabMono = mono(audioCtx);
  tabSrc.connect(tabMono);
  tabMono.connect(merger, 0, 1); // RIGHT channel = "Them" (everyone else)
  let mic;
  try {
    mic = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
  } catch (e) {
    cleanup();
    return fail('Microphone not allowed. Open the extension options and click Grant microphone.');
  }
  openStreams.push(mic);
  mic.getAudioTracks()[0].onended = () => chrome.runtime.sendMessage({ target: 'background', type: 'mic-lost' });
  const micMono = mono(audioCtx);
  audioCtx.createMediaStreamSource(mic).connect(micMono);
  micMono.connect(merger, 0, 0); // LEFT channel = "Me"
  recorder = new MediaRecorder(dest.stream, { mimeType: 'audio/webm;codecs=opus', audioBitsPerSecond: 96000 });
  recorder.ondataavailable = (e) => {
    if (!e.data || !e.data.size) return;
    const s = seq++;
    writes = writes.then(() => ZorvaStore.addChunk(recId, s, e.data));
    if (liveEnabled) {
      liveBuf.push(e.data);
      liveBufBytes += e.data.size;
      if (Date.now() - liveLastFlush >= LIVE_PART_INTERVAL_MS) {
        flushLivePart();
      }
    }
  };
  recorder.onstop = onStopped;
  recorder.start(1000); // a chunk every second
}

function stopRecording(discard) {
  if (recorder && recorder.state !== 'inactive' && !stopping) {
    stopping = true; // a second stop request does nothing
    discardOnStop = discard;
    recorder.stop();
  }
}

function flushLivePart() {
  if (!liveEnabled || liveBuf.length === 0) return;
  const chunks = liveBuf;
  const size = liveBufBytes;
  const partIndex = liveParts++;
  const id = recId;
  const { backendUrl, token } = cfg;
  liveBuf = [];
  liveBufBytes = 0;
  liveLastFlush = Date.now();
  liveBytes += size;
  const blob = new Blob(chunks, { type: 'audio/webm' });
  liveChain = liveChain.then(async () => {
    if (!liveEnabled) return;
    try {
      const res = await fetch(`${backendUrl}/uploads/${id}/parts/${partIndex}`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/octet-stream' },
        body: blob,
        credentials: 'omit',
      });
      if (!res.ok) liveEnabled = false;
    } catch (_) {
      liveEnabled = false;
    }
  });
}

async function tryCompleteLiveUpload(rec) {
  if (!liveEnabled) return false;
  flushLivePart();
  await liveChain;
  if (!liveEnabled || liveParts === 0) return false;
  try {
    const auth = { Authorization: `Bearer ${cfg.token}` };
    if (!rec.meetingId) {
      const r = await fetch(`${cfg.backendUrl}/meetings`, {
        method: 'POST',
        headers: { ...auth, 'Content-Type': 'application/json' },
        body: JSON.stringify({ meet_url: rec.meetUrl, title: rec.title }),
        credentials: 'omit',
      });
      if (!r.ok) return false;
      rec.meetingId = (await r.json()).id;
      await ZorvaStore.putRecording(rec);
    }
    const comp = await fetch(`${cfg.backendUrl}/meetings/${rec.meetingId}/upload-complete`, {
      method: 'POST',
      headers: { ...auth, 'Content-Type': 'application/json' },
      body: JSON.stringify({ upload_id: rec.id, parts: liveParts, bytes: liveBytes }),
      credentials: 'omit',
    });
    return comp.status === 202;
  } catch (_) {
    return false;
  }
}

async function onStopped() {
  await writes;
  cleanup();
  if (discardOnStop) { // never admitted to the meeting: nothing to keep
    await liveChain;
    if (cfg && cfg.backendUrl && cfg.token && !cfg.debugDownload) {
      fetch(`${cfg.backendUrl}/uploads/${recId}`, {
        method: 'DELETE',
        headers: { Authorization: `Bearer ${cfg.token}` },
        credentials: 'omit',
      }).catch(() => {});
    }
    await ZorvaStore.deleteRecording(recId);
    return finish(true, 'discarded');
  }
  const rec = await ZorvaStore.getRecording(recId);
  rec.status = 'pending';
  rec.endedAt = Date.now();
  await ZorvaStore.putRecording(rec);
  if (await tryCompleteLiveUpload(rec)) {
    await ZorvaStore.deleteRecording(rec.id);
    return finish(true);
  }
  const r = await uploadRecording(rec.id, cfg.backendUrl, cfg.token, cfg.debugDownload);
  finish(r.ok, r.error, r.permanent);
}

// Creates the meeting on the first try, uploads, and deletes the local copy ONLY after the server answers 202.
async function uploadRecording(id, backendUrl, token, debugDownload) {
  const rec = await ZorvaStore.getRecording(id);
  if (!rec) return { ok: true };
  const blob = await ZorvaStore.getBlob(id, 'audio/webm');
  if (debugDownload) {
    chrome.runtime.sendMessage({ target: 'background', type: 'download', url: URL.createObjectURL(blob) });
    return { ok: true };
  }
  try {
    const auth = { Authorization: `Bearer ${token}` };
    if (!rec.meetingId) {
      const r = await fetch(`${backendUrl}/meetings`, {
        method: 'POST',
        headers: { ...auth, 'Content-Type': 'application/json' },
        body: JSON.stringify({ meet_url: rec.meetUrl, title: rec.title }),
        credentials: 'omit',
      });
      if (!r.ok) {
        const errMsg = formatUploadError('Could not create the meeting', r.status);
        if (PERMANENT_STATUS.includes(r.status)) {
          rec.status = 'failed';
          rec.lastError = errMsg;
          await ZorvaStore.putRecording(rec);
          return { ok: false, error: rec.lastError, permanent: true };
        }
        throw new Error(errMsg);
      }
      rec.meetingId = (await r.json()).id;
      await ZorvaStore.putRecording(rec); // a retry never creates a second meeting
    }
    const up = await fetch(`${backendUrl}/meetings/${rec.meetingId}/upload-audio`, {
      method: 'POST',
      headers: { ...auth, 'Content-Type': 'audio/webm' },
      body: blob,
      credentials: 'omit',
    });
    if (up.status === 409) {
      await ZorvaStore.deleteRecording(id);
      return { ok: true };
    } // server already has it
    if (up.status === 404) {
      rec.meetingId = null;
      await ZorvaStore.putRecording(rec);
      throw new Error(`Upload failed (HTTP ${up.status}): ${await up.text()}`);
    }
    if (!up.ok) {
      const errMsg = formatUploadError('Upload failed', up.status, await up.text());
      if (PERMANENT_STATUS.includes(up.status)) {
        rec.status = 'failed';
        rec.lastError = errMsg;
        await ZorvaStore.putRecording(rec);
        return { ok: false, error: rec.lastError, permanent: true };
      }
      throw new Error(errMsg);
    }
    await ZorvaStore.deleteRecording(id);
    return { ok: true };
  } catch (e) {
    rec.lastError = String(e.message || e);
    await ZorvaStore.putRecording(rec);
    return { ok: false, error: rec.lastError };
  }
}

async function retryPending(backendUrl, token, includeFailed = false) {
  if (retrying) return;
  retrying = true;
  let failed = 0;
  try {
    const all = await ZorvaStore.listRecordings();
    // 'recording' entries from a crashed session count too (not the one running now)
    const todo = all.filter((r) => (
      r.status === 'pending'
      || (r.status === 'recording' && r.id !== recId)
      || (includeFailed && r.status === 'failed')
    ));
    for (const rec of todo) {
      if (rec.status === 'failed') {
        rec.status = 'pending';
        await ZorvaStore.putRecording(rec);
      }
      const r = await uploadRecording(rec.id, backendUrl, token, false);
      if (!r.ok) failed++;
    }
  } finally {
    retrying = false;
  }
  chrome.runtime.sendMessage({ target: 'background', type: 'retry-finished', ok: failed === 0 });
}

function cleanup() {
  openStreams.forEach((s) => s.getTracks().forEach((t) => t.stop()));
  openStreams.length = 0;
  if (audioCtx) {
    audioCtx.close();
    audioCtx = null;
  }
}

function fail(error) {
  finish(false, error);
}

function finish(ok, error, permanent) {
  chrome.runtime.sendMessage({ target: 'background', type: 'finished', ok, error, permanent, busy: retrying });
}
