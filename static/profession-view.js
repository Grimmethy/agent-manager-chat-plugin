// The profession selector in a chat's header band: what to show and say, as pure functions so a test can check them without a browser.
// static/chat.js reads GET api/chat/professions, sends PATCH api/chat/<id>/profession with {"profession": id} and draws what these return.

function whyNot(status, body) {
  const b = body && typeof body === 'object' ? body : {};
  if (typeof b.error === 'string' && b.error) return b.error;
  return status ? 'HTTP ' + status : 'no answer from the chat plugin';
}

// The list after GET api/chat/professions: the rows with a text id and label, and the server's warning. Anything else is an empty list that says why.
export function professionsFromResponse(status, body) {
  const b = body && typeof body === 'object' ? body : {};
  if (status === 200 && b.ok === true && Array.isArray(b.professions)) {
    const items = b.professions.filter((p) => p && typeof p.id === 'string' && p.id && typeof p.label === 'string');
    return { items, warning: typeof b.warning === 'string' ? b.warning : '' };
  }
  return { items: [], warning: 'The profession list was not read: ' + whyNot(status, body) };
}

// What the row draws. Nothing until both the list and the chat are known. A chat saved before chats had a profession says so.
export function professionBand(list, session, busy, changeNote) {
  if (!list || !session) return { show: false, label: '', colour: null, items: [], note: '', disabled: true };
  const current = typeof session.profession === 'string' && session.profession ? session.profession : '';
  const found = list.items.find((p) => p.id === current);
  return {
    show: true,
    label: found ? found.label : current || 'Profession not set (Conversational)',
    colour: found && typeof found.colour === 'string' ? found.colour : null,
    items: list.items.map((p) => ({ id: p.id, label: p.label, colour: p.colour, selected: p.id === current })),
    note: [list.warning, changeNote].filter((t) => typeof t === 'string' && t).join(' '),
    disabled: !!busy || !list.items.length,
  };
}

// The role and duty a chat's header and list row show: "Role · Duty", or the role alone for a chat without a duty. The role name comes from the profession list, never from this file.
export function roleDutyText(list, session) {
  if (!list || !session) return '';
  const current = typeof session.profession === 'string' ? session.profession : '';
  if (!current) return '';
  const found = Array.isArray(list.items) ? list.items.find((p) => p.id === current) : null;
  const role = found ? found.label : current;
  const duty = typeof session.duty === 'string' && session.duty ? session.duty : '';
  return duty ? role + ' · ' + duty : role;
}

// The answer to the PATCH: only a 200 with ok and a session is a change; anything else keeps the old profession and says why.
export function professionOutcome(status, body) {
  const b = body && typeof body === 'object' ? body : {};
  if (status === 200 && b.ok === true && b.session && typeof b.session === 'object') return { ok: true, session: b.session, note: '' };
  return { ok: false, session: null, note: 'Profession not changed: ' + whyNot(status, body) };
}
