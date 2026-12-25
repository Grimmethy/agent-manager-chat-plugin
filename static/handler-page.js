// Pure builder for the handler page panel. Touches no DOM, starts no timers.
//
// Input shape (handlerPage):
//   {
//     page: string,                              // persona text, shown escaped
//     errors: string[],                          // each shown as an escaped line
//     waiting: [{ id, asker: string, asker_id, words: string, since: string }]
//   }
// This is the shape cletus_handler_page.handler_page() returns. Missing page/errors/waiting are treated as empty. `esc` must be a function
// that escapes & < > " ' and is supplied by the caller.

const WRAP = 'overflow-wrap: anywhere';

// Draws (or clears) the block in `host`. The open/closed state lives in `openMap` (session id -> boolean) and is
// reapplied after every redraw. A bad payload clears the host instead of throwing.
export function drawHandlerBlock(host, handlerPage, esc, sessionId, openMap) {
  if (!host) return;
  if (!handlerPage) { host.innerHTML = ''; return; }
  let html;
  try {
    html = handlerPageHtml(handlerPage, esc);
  } catch (e) {
    host.innerHTML = '';
    if (typeof console !== 'undefined') console.warn('handler page not drawn:', e && e.message);
    return;
  }
  host.innerHTML = html;
  const d = host.querySelector('details.handler-page');
  if (d) d.open = openMap.get(sessionId) === true;
}

// Records a details toggle for the session. `toggle` does not bubble, so the caller listens with capture.
export function noteHandlerToggle(openMap, sessionId, target) {
  if (target && typeof target.matches === 'function' && target.matches('details.handler-page')) {
    openMap.set(sessionId, target.open === true);
  }
}

// Short local time for a waiting-question stamp, e.g. "Dec 23, 3:56 PM" in the browser's own zone.
// A stamp that does not parse is returned as it came (the caller escapes it).
const SHORT_TIME = new Intl.DateTimeFormat('en-US', {
  month: 'short',
  day: 'numeric',
  hour: 'numeric',
  minute: '2-digit',
});

export function formatSince(stamp) {
  if (stamp == null) return '';
  const raw = String(stamp);
  const ms = Date.parse(raw);
  if (Number.isNaN(ms)) return raw;
  return SHORT_TIME.format(new Date(ms)).replace(/\u202f/g, ' ');
}

export function handlerPageHtml(handlerPage, esc) {
  if (typeof esc !== 'function') {
    throw new TypeError('handlerPageHtml: esc must be a function');
  }
  const page = handlerPage || {};
  const s = (v) => esc(v == null ? '' : String(v));
  const text = s(page.page);
  const errors = Array.isArray(page.errors) ? page.errors : [];
  const requests = Array.isArray(page.waiting) ? page.waiting : [];

  const errorLines = errors
    .map((e) => `<div class="handler-page-error">${s(e)}</div>`)
    .join('');

  let questions;
  if (requests.length === 0) {
    questions = '<p class="handler-page-empty">No waiting questions</p>';
  } else {
    const items = requests
      .map((r) => {
        const req = r || {};
        return (
          '<div class="handler-page-request">' +
          `<div class="wq-meta">${s(req.asker)} · ${s(formatSince(req.since))}</div>` +
          `<div class="wq-words">${s(req.words)}</div>` +
          '</div>'
        );
      })
      .join('');
    questions = `<div class="handler-page-requests">${items}</div>`;
  }

  return (
    '<details class="handler-page"><summary>Handler page</summary>' +
    `<div class="handler-page-text" style="${WRAP}">${text}</div>` +
    errorLines +
    '<h4>Waiting questions</h4>' +
    questions +
    '</details>'
  );
}

// Decides what the block should show for a loaded or just-finished session. Resolves to {handlerPage} to draw
// (null clears the block), or to null when the chat changed during the read, so nothing is drawn into it.
// A session that carries handlerPage uses it as is. A cletus-handler session without it is read once through
// readChat(id); a failed read rejects, and the caller keeps the block already shown. Other chats resolve to null-handlerPage.
export async function resolveHandlerPage(session, readChat, isStillCurrent) {
  if (session && session.handlerPage) return { handlerPage: session.handlerPage };
  if (session && session.profession === 'cletus-handler' && session.id) {
    const full = await readChat(session.id);
    if (!isStillCurrent(session.id)) return null;
    return { handlerPage: full && full.handlerPage };
  }
  return { handlerPage: null };
}
