const PHASE0_ANY_TAB = false; // Phase 1e: Google Meet only.
const SUPPORTED = ['Google Meet', 'Zoom (web)', 'Teams (web)']; // Phase 2: Google Meet, Zoom (web), and Teams (web)
const CHAT_MESSAGE = 'Heads up: I am recording the audio of this meeting with Zorva to write notes. Tell me if you do not want to be recorded.';
const $ = (id) => document.getElementById(id);

function platformOf(url) {
  let h;
  try {
    h = new URL(url).hostname;
  } catch {
    return null;
  }
  if (PHASE0_ANY_TAB && url.startsWith('http')) return h; // PHASE 0
  if (h === 'meet.google.com') return 'Google Meet';
  if (h === 'zoom.us' || h.endsWith('.zoom.us')) return 'Zoom (web)';
  if (h === 'teams.microsoft.com' || h === 'teams.live.com' || h === 'teams.cloud.microsoft') return 'Teams (web)';
  return null;
}

async function render() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  const st = await chrome.storage.session.get(['recording', 'platform', 'lastResult', 'meetState', 'probed', 'warning']);
  const platform = tab && tab.url ? platformOf(tab.url) : null;
  const supported = !!platform && (PHASE0_ANY_TAB || SUPPORTED.includes(platform)); // PHASE 0
  const btn = $('toggle');
  $('consent').parentElement.hidden = !!st.recording; // the box only matters before Start
  $('copy').hidden = !!st.recording;
  btn.textContent = st.recording ? 'Stop and send to Zorva' : 'Start recording';
  const recInfo = (st.platform === 'zoom' || st.platform === 'teams')
    ? 'Recording... Press Stop when the meeting ends. Closing or reloading the tab also stops it.'
    : (st.meetState === 'unknown' && st.probed ? 'Recording. Zorva cannot read the meeting state: press Stop when the meeting ends.' : 'Recording...');
  const readyInfo = supported
    ? (platform === 'Google Meet' ? `Ready: ${platform}` : `Ready: ${platform}. Join in the browser, not the desktop app.`)
    : 'Open a Google Meet, Zoom (web) or Teams (web) tab to record.';
  $('info').textContent = st.recording
    ? (st.warning || recInfo)
    : (st.lastResult || readyInfo);

  function refresh() {
    btn.disabled = st.recording ? false : !(supported && $('consent').checked);
  }

  $('consent').onchange = refresh;
  refresh();

  const allRecs = await ZorvaStore.listRecordings();
  const waiting = allRecs.filter((r) => r.status === 'pending' || (!st.recording && r.status === 'recording')).length;
  const failedRecs = allRecs.filter((r) => r.status === 'failed');
  const failed = failedRecs.length;
  const parts = [];
  if (waiting > 0) parts.push(`${waiting} recording(s) saved in this browser, waiting to upload.`);
  if (failed > 0) {
    const errSnippet = String(failedRecs[0].lastError || '').slice(0, 120);
    parts.push(`${failed} recording(s) could not be uploaded (${errSnippet}). They are kept in this browser. Press Retry upload to try again.`);
  }
  $('pending').textContent = parts.join(' ');
  $('retry').hidden = waiting + failed === 0;
  $('retry').onclick = async () => {
    await chrome.runtime.sendMessage({ target: 'background', type: 'retry' });
    window.close();
  };
  $('copy').onclick = async () => {
    await navigator.clipboard.writeText(CHAT_MESSAGE);
    $('info').textContent = 'Copied. Paste it into the meeting chat.';
  };
  btn.onclick = async () => {
    btn.disabled = true;
    const type = st.recording ? 'stop' : 'start';
    const reply = await chrome.runtime.sendMessage({
      target: 'background', type, title: $('title').value.trim(),
      tab: { id: tab.id, url: tab.url, title: tab.title },
    });
    if (reply && !reply.ok) $('info').textContent = reply.error;
    else window.close();
  };
}

render();
