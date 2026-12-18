const PHASE0_ANY_TAB = true; // PHASE 0: treat any http/https tab as supported (platform = hostname)
const SUPPORTED = ['Google Meet']; // Phase 2 adds 'Zoom (web)' and 'Teams (web)'
const CHAT_MESSAGE = 'Heads up: I am recording the audio of this meeting with Zorva to write notes. Tell me if you do not want to be recorded.';
const $ = (id) => document.getElementById(id);

function platformOf(url) {
  const h = new URL(url).hostname;
  if (PHASE0_ANY_TAB && url.startsWith('http')) return h; // PHASE 0
  if (h === 'meet.google.com') return 'Google Meet';
  if (h.endsWith('zoom.us')) return 'Zoom (web)';
  if (h === 'teams.microsoft.com' || h === 'teams.live.com') return 'Teams (web)';
  return null;
}

async function render() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  const st = await chrome.storage.session.get(['recording', 'lastResult', 'meetState', 'probed', 'warning']);
  const platform = tab && tab.url ? platformOf(tab.url) : null;
  const supported = !!platform && (PHASE0_ANY_TAB || SUPPORTED.includes(platform)); // PHASE 0
  const btn = $('toggle');
  $('consent').parentElement.hidden = !!st.recording; // the box only matters before Start
  $('copy').hidden = !!st.recording;
  btn.textContent = st.recording ? 'Stop and send to Zorva' : 'Start recording';
  $('info').textContent = st.recording
    ? (st.warning || (st.meetState === 'unknown' && st.probed ? 'Recording. Zorva cannot read the meeting state: press Stop when the meeting ends.' : 'Recording...'))
    : (st.lastResult || (supported ? `Ready: ${platform}` : 'Open a Google Meet tab to record.'));

  function refresh() {
    btn.disabled = st.recording ? false : !(supported && $('consent').checked);
  }

  $('consent').onchange = refresh;
  refresh();

  const pending = (await ZorvaStore.listRecordings()).length;
  $('pending').textContent = pending ? `${pending} recording(s) saved in this browser, waiting to upload.` : '';
  $('retry').hidden = !pending;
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
