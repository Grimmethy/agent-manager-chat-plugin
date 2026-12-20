// The Premium toggle in a chat's header band (step 1 of 6: view logic only, nothing imports this yet).
// Pure wording and decisions, so a test can check them without a browser. The page (a later step) reads
// GET api/chat/<id>/premium-toggle, sends PATCH api/chat/<id>/premium-toggle with {"on": true|false}, and draws what these return.
// Premium is off by default and has no profession lock. Colours are amber/gold, distinct from the Edits red.

// Why an answer is not usable, in words: the server's own reason first, then the bare status, then "no answer".
function whyNot(status, body) {
  const b = body && typeof body === 'object' ? body : {};
  if (typeof b.error === 'string' && b.error) return b.error;
  return status ? 'HTTP ' + status : 'no answer from the chat plugin';
}

function isOk(status) {
  return typeof status === 'number' && status >= 200 && status < 300;
}

const ON_COLORS = { text: '#f5b301', border: '#b45309', background: '#fef3c7' };
const OFF_COLORS = { text: '#78716c', border: '#a8a29e', background: '#f5f5f4' };

// What the band knows after GET. Only a 2xx with an object body is a read; a missing `on` means off, and an `on` that is not a boolean is not read.
export function premiumFromResponse(status, body) {
  if (!isOk(status) || !body || typeof body !== 'object') {
    return { read: false, on: false, note: 'Premium state not read: ' + whyNot(status, body) };
  }
  if (body.on === undefined) return { read: true, on: false, note: '' };
  if (typeof body.on !== 'boolean') {
    return { read: false, on: false, note: 'Premium state not read: ' + whyNot(status, body) };
  }
  return { read: true, on: body.on, note: '' };
}

// What the band draws. An unread view has no button, because there is nothing safe to flip, and shows its note.
// busy disables the button while a change is in flight; extraNote (the last refusal) is appended to the note.
export function premiumBand(view, busy, extraNote) {
  const read = !!(view && view.read);
  const on = read && view.on === true;
  const parts = [read ? (view.note || '') : (view && view.note) || 'Premium state not read.', extraNote];
  const note = parts.filter((t) => typeof t === 'string' && t).join(' ');
  return {
    label: 'Premium',
    on,
    note,
    colors: on ? ON_COLORS : OFF_COLORS,
    button: read ? { label: on ? 'Turn off' : 'Turn on', disabled: !!busy } : null,
  };
}

// The PATCH body that flips the state shown; null when the state is unknown, so the page sends nothing.
export function premiumPatchBody(view) {
  if (!view || !view.read) return null;
  return { on: !view.on };
}

// The answer to the PATCH: only a 2xx with a boolean on is a change; anything else keeps the old state and says why.
export function premiumToggleOutcome(status, body) {
  if (isOk(status) && body && typeof body === 'object' && typeof body.on === 'boolean') {
    return { ok: true, view: premiumFromResponse(status, body), note: '' };
  }
  return { ok: false, view: null, note: 'Premium not changed: ' + whyNot(status, body) };
}

