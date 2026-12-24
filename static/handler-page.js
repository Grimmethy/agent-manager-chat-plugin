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
    const rows = requests
      .map((r) => {
        const req = r || {};
        return `<tr><td>${s(req.asker)}</td><td>${s(req.since)}</td><td style="${WRAP}">${s(req.words)}</td></tr>`;
      })
      .join('');
    questions =
      '<table class="handler-page-requests"><thead><tr><th>Asker</th><th>Since</th><th>Words</th></tr></thead>' +
      `<tbody>${rows}</tbody></table>`;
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
