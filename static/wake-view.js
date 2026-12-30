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
