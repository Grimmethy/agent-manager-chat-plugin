// The switch in a chat's header band that lets stuck critical work start the chat by itself (chat_wake.py). Pure wording and decisions, so a
// test can check them without a browser: static/chat.js reads wakeOnEvents from the chat, sends PATCH api/chat/<id>/wake-on-events with
// {"on": true|false} and draws what wakeBand returns.

export function wakeBand(session, busy, note) {
  if (!session || session.status !== 'active') return { show: false, label: '', buttonLabel: '', buttonDisabled: true, note: '' };
  const on = session.wakeOnEvents === true;
  return {
    show: true,
    label: on ? 'Starts by itself for stuck critical work' : 'Starts only when written to',
    buttonLabel: on ? 'Turn self-start off' : 'Turn self-start on',
    buttonDisabled: !!busy,
    note: note || '',
  };
}

// The answer to the PATCH: only a 200 with ok and a boolean is a change. Anything else keeps the old state and says why.
export function wakeOutcome(status, body) {
  const b = body && typeof body === 'object' ? body : {};
  if (status === 200 && b.ok === true && typeof b.wakeOnEvents === 'boolean') return { ok: true, on: b.wakeOnEvents, note: '' };
  const why = typeof b.error === 'string' && b.error ? b.error : status ? 'HTTP ' + status : 'no answer from the chat plugin';
  return { ok: false, on: false, note: 'Self-start not changed: ' + why };
}

// The second switch: a chat that hands work to other chats starts its next round when all of them reported back (chat_rounds.py).
// `rounds` is the answer of GET api/chat/<id>/auto-rounds; without one the switch was never set in this chat and nothing is shown.
export function roundsBand(session, rounds, busy, note) {
  if (!session || session.status !== 'active' || !rounds || typeof rounds.on !== 'boolean') {
    return { show: false, label: '', buttonLabel: '', buttonDisabled: true, note: '' };
  }
  return {
    show: true, label: String(rounds.label || ''), buttonLabel: rounds.on ? 'Turn rounds off' : 'Turn rounds on', buttonDisabled: !!busy, note: note || '',
  };
}

// Why a PATCH changed nothing, or '' when it did.
export function roundsRefusal(status, body) {
  const b = body && typeof body === 'object' ? body : {};
  if (status === 200 && b.ok === true) return '';
  const why = typeof b.error === 'string' && b.error ? b.error : status ? 'HTTP ' + status : 'no answer from the chat plugin';
  return 'Rounds not changed: ' + why;
}
