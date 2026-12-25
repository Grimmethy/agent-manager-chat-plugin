// static/response-queue-view.js
// Pure helpers for the response queue panel (FF-4). No DOM at import time,
// no timers, no polling. The page script (FF-5) calls loadQueue on mount,
// on the Retry tap, and on the chat-state event; nothing here repeats.

const STORAGE_KEY = 'response-queue-open';

// Pure. A page reached through the host plugin proxy needs the root address;
// anywhere else the relative address is kept. Missing or non-string pathname
// falls back to the relative address.
export function queueUrl(pathname) {
  if (typeof pathname === 'string' && pathname.includes('/api/plugins/') && pathname.includes('/proxy/')) {
    return '/api/response-queue';
  }
  return 'api/response-queue';
}

// GET /api/response-queue returns { queue: [...] }. Accept the bare array
// and { items } too, so a wrapper shape change cannot silently read as empty.
export function itemsOf(body) {
  if (Array.isArray(body)) return body;
  if (body && Array.isArray(body.queue)) return body.queue;
  if (body && Array.isArray(body.items)) return body.items;
  return [];
}

// Who the row waits on: a role-question waits on its holder; an
// answer-awaiting-reply waits on the chat that must answer.
export function waitsOn(row) {
  if (row.kind === 'role-question' && row.holder) return String(row.holder);
  if (row.chatId) return 'chat ' + String(row.chatId);
  if (row.holder) return String(row.holder);
  return '-';
}

// Never throws. Returns { ok:true, items } or { ok:false, reason }.
export async function loadQueue(fetchFn, pathname) {
  try {
    // A page reached through the host plugin proxy needs the root address to
    // reach the queue; queueUrl chooses between the root and relative address.
    const res = await fetchFn(queueUrl(pathname));
    if (!res.ok) return { ok: false, reason: 'Server returned ' + res.status };
    const body = await res.json();
    return { ok: true, items: itemsOf(body) };
  } catch (err) {
    return { ok: false, reason: (err && err.message) || 'Network error' };
  }
}

function esc(value) {
  return String(value == null ? '' : value)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

// state: { ok, items } or { ok:false, reason }. open: whether the <details> is open.
export function renderPanel(state, open) {
  const count = state.ok ? state.items.length : 0;
  const label = state.ok ? count + ' waiting' : 'unavailable';
  const head = '<summary class="rq-summary">Response queue (' + label + ')</summary>';
  let body;
  if (!state.ok) {
    body = '<div class="rq-error"><p>Could not load the response queue: ' + esc(state.reason) +
      '</p><button type="button" class="rq-retry" data-action="retry">Retry</button></div>';
  } else if (state.items.length === 0) {
    body = '<p class="rq-empty">Nothing waiting</p>';
  } else {
    const rows = state.items.map((row) =>
      '<li class="rq-row"><span class="rq-kind">' + esc(row.kind || 'item') + '</span>' +
      '<span class="rq-waits">' + esc(waitsOn(row)) + '</span>' +
      '<time class="rq-since">' + esc(row.since || row.createdAt || '') + '</time></li>'
    ).join('');
    body = '<ol class="rq-list">' + rows + '</ol>';
  }
  return '<details class="rq-panel"' + (open ? ' open' : '') + '>' + head + body + '</details>';
}

export const PHONE_QUERY = '(max-width: 600px)';

// A stored choice wins. With none: closed on a phone-width screen, open otherwise.
// Blocked storage or a missing matchMedia falls back without throwing.
export function readOpenSetting(storage, matchMediaFn) {
  let stored = null;
  try {
    stored = storage.getItem(STORAGE_KEY);
  } catch (err) {
    stored = null;
  }
  if (stored === '0') return false;
  if (stored === '1') return true;
  try {
    if (typeof matchMediaFn === 'function') {
      const q = matchMediaFn(PHONE_QUERY);
      if (q && q.matches) return false;
    }
  } catch (err) {
    // Fall through to open.
  }
  return true;
}

export function writeOpenSetting(storage, open) {
  try {
    storage.setItem(STORAGE_KEY, open ? '1' : '0');
  } catch (err) {
    // Blocked storage: the panel still works, the choice just is not kept.
  }
}
