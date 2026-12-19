// Stop and End for a chat's running turn, shown in the pane's header band and on the mini tile. No DOM and no timers here: static/chat.js
// and static/multi-chat.js draw what runView() returns and report what happened (the stop answer, a `stopped` frame, the stream ending).
// Stop is POST api/chat/<id>/stop (200 {"status": "stopping"}, 404 when no turn runs); End is POST api/chat/<id>/close (routes/chat.py).
// One store serves the whole page, so a chat shows the same state in its pane and on its tile, also after the pane was redrawn.

const FAILED = 'Stop failed';

export function createRunStore() {
  // done: this page saw the turn end (or was told none runs), so a `busy` flag from a list read before that is stale.
  const chats = new Map(); // id -> { turn, sending, done, asked, stopping, sawStopped, note }
  const entry = (id) => {
    if (!chats.has(id)) chats.set(id, { turn: 0, sending: false, done: false, asked: false, stopping: false, sawStopped: false, note: '' });
    return chats.get(id);
  };
  return {
    // This page started a turn: whatever the last one left behind is gone.
    started(id) {
      Object.assign(entry(id), { turn: entry(id).turn + 1, sending: true, done: false, asked: false, stopping: false, sawStopped: false, note: '' });
    },
    // A `stopped` frame arrived on this page's stream: the stop worked.
    sawStopped(id) {
      const e = chats.get(id);
      if (e) Object.assign(e, { sawStopped: true, stopping: false, note: '' });
    },
    // This page's stream ended, however it ended. A stop that was asked for and never confirmed by a `stopped` frame has failed.
    finished(id) {
      const e = chats.get(id);
      if (!e || !e.sending) return;
      e.sending = false;
      e.done = true;
      e.stopping = false;
      if (e.asked && !e.sawStopped && !e.note) e.note = FAILED + ': the reply ended without stopping';
    },
    // The chat list says no turn runs and this page has no stream for it: a stop asked for earlier is over.
    idle(id) {
      const e = chats.get(id);
      if (e && !e.sending) Object.assign(e, { done: false, asked: false, stopping: false });
    },
    // POSTs the stop, once at a time. The answer of an older turn, or one that comes after the `stopped` frame, changes nothing.
    async stop(id, fetchFn, onChange) {
      const e = entry(id);
      if (e.stopping) return;
      Object.assign(e, { asked: true, stopping: true, sawStopped: false, note: '' });
      const turn = e.turn;
      onChange();
      let status = 0; let body = null;
      try {
        const resp = await fetchFn(`api/chat/${encodeURIComponent(id)}/stop`, { method: 'POST' });
        status = resp.status;
        body = await resp.json().catch(() => null);
      } catch (err) { /* no answer: status stays 0 and is worded below */ }
      if (chats.get(id) !== e || e.turn !== turn || e.sawStopped) return;
      if (!(status === 200 && body && body.status === 'stopping')) {
        e.stopping = false;
        if (status === 404 && !e.sending) e.done = true;
        e.note = FAILED + ': ' + (status === 404 ? 'no reply is running for this chat' : status ? 'HTTP ' + status : 'no answer from the chat plugin');
      }
      onChange();
    },
    forget(id) { chats.delete(id); },
    // What to draw for one chat. rowBusy is the chat list's `busy` flag (a turn this page may not be streaming itself).
    view(id, rowBusy) {
      const e = chats.get(id);
      const running = !!(e && e.sending) || (!!rowBusy && !(e && e.done));
      const note = e ? e.note : '';
      const stopping = running && !!(e && e.stopping);
      return { show: running || !!note, showStop: running, stopLabel: stopping ? 'Stopping…' : 'Stop', stopDisabled: stopping, note };
    },
  };
}

export const runStore = createRunStore();
