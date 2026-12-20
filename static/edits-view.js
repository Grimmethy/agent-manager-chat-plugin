// The Edits toggle in a chat's header band (chat toggles FF-1, owner 2026-12-16: Edits is off by default and on shows a red mark).
// Pure wording and decisions, so a test can check them without a browser: static/chat.js reads GET api/chat/<id>/edits, sends
// PATCH api/chat/<id>/edits with {"on": true|false} and draws what these functions return (routes/chat.py answers both).

// Why an answer is not usable, in words: the server's own reason first, then the bare status, then "no answer".
function whyNot(status, body) {
  const b = body && typeof body === 'object' ? body : {};
  if (typeof b.error === 'string' && b.error) return b.error;
  return status ? 'HTTP ' + status : 'no answer from the chat plugin';
}

// What the band knows after GET api/chat/<id>/edits. Only a 200 with ok and a boolean edits counts; anything else is "not read" and says why.
// The mark and the note come from the server's own policy (chat_sandbox.resolve_policy): mark is 'red' only while Edits is on, and the note
// holds why a locked profession is always off or why the sandbox could not start.
export function editsFromResponse(status, body) {
  const b = body && typeof body === 'object' ? body : {};
  if (status === 200 && b.ok === true && typeof b.edits === 'boolean') {
    const policy = b.policy && typeof b.policy === 'object' ? b.policy : {};
    return { known: true, on: b.edits, mark: policy.mark === 'red' ? 'red' : null, note: typeof policy.note === 'string' ? policy.note : '' };
  }
  return { known: false, on: false, mark: null, note: 'Edits state not read: ' + whyNot(status, body) };
}

// What "off" means, and no more than the turn path enforces: the model's tools. A command the user approves by hand is not a turn.
export const OFF_NOTE = 'The model can read files, not change them or run commands.';

// What the band draws. view is null until the first read (nothing is shown then); busy disables the button while a change is in flight;
// extraNote is the refusal of the last change. An unread state shows its note and no button, because there is nothing safe to flip.
export function editsBand(view, busy, extraNote) {
  if (!view) return { show: false, label: '', mark: null, buttonLabel: '', buttonDisabled: false, note: '' };
  if (!view.known) return { show: true, label: 'Edits unknown', mark: null, buttonLabel: '', buttonDisabled: true, note: view.note };
  const note = [view.on ? '' : OFF_NOTE, view.note, extraNote].filter((t) => typeof t === 'string' && t).join(' ');
  return {
    show: true,
    label: view.on ? 'Edits on' : 'Edits off',
    mark: view.on ? view.mark || 'red' : null,
    buttonLabel: view.on ? 'Turn Edits off' : 'Turn Edits on',
    buttonDisabled: !!busy,
    note,
  };
}

// The PATCH body that flips the state the band shows.
export function editsPatchBody(view) {
  return { on: !(view && view.on) };
}

// The answer to the PATCH: only a 200 with ok and a boolean edits is a change; a refusal (a locked profession answers 403 with its reason,
// a chat that ended answers 404) keeps the old state and says why.
export function editsToggleOutcome(status, body) {
  const b = body && typeof body === 'object' ? body : {};
  if (status === 200 && b.ok === true && typeof b.edits === 'boolean') return { ok: true, view: editsFromResponse(200, body), note: '' };
  return { ok: false, view: null, note: 'Edits not changed: ' + whyNot(status, body) };
}
