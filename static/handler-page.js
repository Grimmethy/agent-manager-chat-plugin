// Pure builder for the handler page panel. Touches no DOM, starts no timers.
//
// Input shape (handlerPage):
//   {
//     text: string,                              // page text, shown escaped
//     errors: string[],                          // each shown as an escaped line
//     requests: [{ asker: string, since: string, words: string }]
//   }
// Missing text/errors/requests are treated as empty. `esc` must be a function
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
  const text = s(page.text);
  const errors = Array.isArray(page.errors) ? page.errors : [];
  const requests = Array.isArray(page.requests) ? page.requests : [];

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
