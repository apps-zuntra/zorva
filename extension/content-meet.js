// Runs in meet.google.com tabs. Every phrase and selector lives in the first block so a Meet change is a one-file fix.
const IN_CALL = [
  '[aria-label*="Leave call" i]',
  'button[data-tooltip*="Leave call" i]',
  '[aria-label*="Show everyone" i]',
  '[aria-label*="Chat with everyone" i]',
];
const PHRASES = {
  lobby: ['asking to join', 'waiting for host'],
  left: ['you left the meeting'],
  ended: ['the call ended', 'the host ended the meeting'],
  removed: ["you've been removed"],
  denied: ["you can't join this video call", "you can't join this call", 'denied your request'],
};
const END_STATES = ['left', 'ended', 'removed', 'denied'];
const HOLD_MS = 3000; // an end state must stay on screen this long before it is reported

const norm = (s) => (s || '').replace(/[\u2018\u2019]/g, "'").toLowerCase();
let candidate = { state: null, since: 0 };
let lastSent = null;

function readState() {
  // The control bar is present only while the user is in the call. Check it first, so chat
  // messages and captions (page text too) are never read as an end-of-call message.
  if (IN_CALL.some((sel) => document.querySelector(sel))) return 'in_call';
  const text = norm(document.body ? document.body.innerText : '');
  for (const state of ['denied', 'removed', 'ended', 'left', 'lobby']) {
    if (PHRASES[state].some((p) => text.includes(p))) return state;
  }
  return 'unknown';
}

function tick() {
  try {
    const state = readState();
    const now = Date.now();
    if (state !== candidate.state) candidate = { state, since: now };
    const hold = END_STATES.includes(state) ? HOLD_MS : 0;
    if (now - candidate.since >= hold && state !== lastSent) {
      lastSent = state;
      chrome.runtime.sendMessage({ target: 'background', type: 'meet-state', state }).catch(() => {});
    }
  } catch (e) { /* extension was reloaded: this old script just stops reporting */ }
}

// The background asks for the current state when a recording starts (it may have been reported before Start).
chrome.runtime.onMessage.addListener((msg) => {
  if (msg && msg.type === 'report-state') lastSent = null;
});

setInterval(tick, 1000);
