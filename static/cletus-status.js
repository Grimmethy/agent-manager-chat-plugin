// Shows why Cletus is not on Discord, only when he is not connected. Tap to dismiss. Fits a 375 px screen.
const showCletusStatus = (text) => {
  const chip = document.createElement('button');
  chip.type = 'button';
  chip.className = 'cletus-discord-status';
  chip.textContent = 'Cletus on Discord: ' + text;
  chip.style.cssText = 'display:block;width:100%;box-sizing:border-box;margin:0 0 8px;padding:8px 10px;'
    + 'font:12px/1.4 sans-serif;text-align:left;overflow-wrap:anywhere;background:#3a2a10;color:#ffd98a;'
    + 'border:1px solid #7a5a1a;border-radius:6px;';
  chip.addEventListener('click', () => chip.remove());
  // Put the strip on its own row directly above the chat send row, so it never
  // covers the message box or its buttons. Fall back to the body only if the row is absent.
  const row = document.querySelector('.chat-send-row');
  if (row && row.parentNode) row.parentNode.insertBefore(chip, row);
  else document.body.appendChild(chip);
};

(async () => {
  try {
    const res = await fetch('api/cletus/discord/status');
    if (!res.ok) throw new Error('HTTP ' + res.status);
    const status = await res.json();
    if (status.state === 'connected' || status.state === 'connecting') return;
    showCletusStatus(status.state + (status.detail ? ' - ' + status.detail : ''));
  } catch (err) {
    showCletusStatus('status unavailable (' + err.message + ')');
  }
})();
