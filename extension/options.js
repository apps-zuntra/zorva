const $ = (id) => document.getElementById(id);
const isLocal = (u) => /^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/.test(u);

chrome.storage.local.get(['backendUrl', 'token']).then((c) => {
  $('backendUrl').value = c.backendUrl || 'http://localhost:8000';
  $('token').value = c.token || '';
});

$('save').onclick = async () => {
  const url = $('backendUrl').value.trim().replace(/\/$/, '');
  if (!isLocal(url)) { // a hosted server: ask Chrome for permission to that one origin
    const ok = await chrome.permissions.request({ origins: [url + '/*'] });
    if (!ok) {
      $('msg').textContent = 'Permission to reach this server was denied.';
      return;
    }
  }
  await chrome.storage.local.set({ backendUrl: url, token: $('token').value.trim() });
  $('msg').textContent = 'Saved.';
};

$('test').onclick = async () => {
  try {
    const url = $('backendUrl').value.trim().replace(/\/$/, '');
    const res = await fetch(`${url}/system/auth-status`, {
      headers: { Authorization: `Bearer ${$('token').value.trim()}` },
      credentials: 'omit',
    });
    if (!res.ok) {
      $('msg').textContent = `Server answered HTTP ${res.status}`;
      return;
    }
    const data = await res.json();
    $('msg').textContent = data.is_signed_in
      ? 'Connected.'
      : 'Server reached, but the token was not accepted. Generate a new token in Settings.';
  } catch (e) {
    $('msg').textContent = 'Cannot reach the backend: ' + e.message;
  }
};

$('mic').onclick = async () => { // visible page, so Chrome can show its permission prompt
  try {
    const s = await navigator.mediaDevices.getUserMedia({ audio: true });
    s.getTracks().forEach((t) => t.stop());
    $('msg').textContent = 'Microphone allowed.';
  } catch (e) {
    $('msg').textContent = 'Microphone blocked: ' + e.message;
  }
};
