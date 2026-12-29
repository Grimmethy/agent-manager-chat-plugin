// Plugin-page status: shows whether Cletus is connected to Discord and since when, in one wrapping column no wider than 375 px.
// When he is not connected, the reason is shown too (tap to dismiss). Fills #cletus-connection-status from the status route.
const cletusStatusLine = (status) => {
  if (status.connected) return 'Connected since ' + (status.since || '-');
  return 'Not connected since ' + (status.since || '-');
};

const showCletusStatus = (text, dismissible) => {
  const line = document.getElementById('cletus-connection-status');
  if (line) line.textContent = text;
  if (!dismissible || !line) return;
  line.addEventListener('click', () => { line.textContent = ''; });
};

(async () => {
  try {
    const res = await fetch('api/cletus/discord/status');
    if (!res.ok) throw new Error('HTTP ' + res.status);
    const status = await res.json();
    showCletusStatus(cletusStatusLine(status) + (!status.connected && status.detail ? ' (' + status.detail + ')' : ''), !status.connected);
  } catch (err) {
    showCletusStatus('Cletus status unavailable (' + err.message + ')', false);
  }
})();
