// What the full-size chat pane shows about its chat: the profession colour for its border and header band, the state word and the state
// effects. Pure functions, no DOM, no timers: static/chat.js calls them when something happens (a chat loads, a reply arrives, a request
// gets no answer, the pane is touched) and draws the result. The effects are chat-effects.js's; the card model is mini-card.js's, so the
// full pane and the small tile of a chat cannot disagree. Tested with `node --test` (test/pane-state.test.mjs).
import { cardModel } from './mini-card.js';

export const CRITICAL_UNKNOWN_NOTE = 'Critical state unknown: it will show on the next refresh.';

// The answer of one request says whether the chat plugin can be reached: no answer at all, or the dashboard's proxy saying it cannot reach
// the plugin. Any other status, an error included, came from a plugin that is there.
export function connectedFromStatus(status) {
  return !(!status || status === 502 || status === 503 || status === 504);
}

// The status inside an error thrown by chat.js's fetchJson ('<url> -> 502'); 0 when the request got no answer.
export function statusFromError(error) {
  const m = / -> (\d{3})$/.exec(String((error && error.message) || ''));
  return m ? Number(m[1]) : 0;
}

// The key of what this chat is waiting on the owner for: its undecided command proposals. '' when there is nothing. A different
// proposal gives a different key, so a chat that was looked at shakes again for a new one.
export function needKey(session) {
  const ids = [];
  for (const entry of (session && Array.isArray(session.transcript) ? session.transcript : [])) {
    for (const p of (entry && Array.isArray(entry.commandProposals) ? entry.commandProposals : [])) {
      if (p && p.status === 'pending') ids.push(String(p.proposalId));
    }
  }
  return ids.length ? String(session.id) + ':' + ids.join(',') : '';
}

// The critical slot, from the chat record's own field: true or 'own' holds it, 'transient' or 'other' is the dimmer pulse, absent or
// false is not critical. Anything else cannot be read: no orange border, and the pane says so.
export function criticalOf(session) {
  const value = session ? session.critical : undefined;
  if (value === undefined || value === null || value === false) return { critical: null, unknown: false };
  if (value === true || value === 'own') return { critical: 'own', unknown: false };
  if (value === 'transient' || value === 'other') return { critical: 'other', unknown: false };
  return { critical: null, unknown: true };
}

// list: professionsFromResponse()'s {items}. seenNeed: the needKey the owner has already looked at. busy: a reply is running.
export function paneState({ session, list, connected, seenNeed, busy, reducedMotion }) {
  const need = needKey(session);
  const { critical, unknown } = criticalOf(session);
  const card = cardModel({
    id: session ? session.id : '',
    profession: session ? session.profession : '',
    state: { needsOwner: !!need, opened: !!need && need === seenNeed, disconnected: !connected, critical },
  }, { professions: list && Array.isArray(list.items) ? list.items : [] }, reducedMotion);
  let stateWord = card.stateWord;
  // The mini card says 'ready' for a chat that was looked at; the pane does not while an approval still waits or a reply is running.
  if (stateWord === 'ready' && need) stateWord = 'needs you';
  else if (stateWord === 'ready' && busy) stateWord = 'working';
  return {
    colour: card.colour,
    textColour: card.textColour,
    stateWord,
    classes: card.classes,
    marker: card.marker,
    note: unknown && connected ? CRITICAL_UNKNOWN_NOTE : '',
  };
}
