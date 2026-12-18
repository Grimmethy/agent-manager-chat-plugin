// Show/hide state on the chat screen (feature dashboard-sidebar FF-1, chat screen side; the host-page buttons are a separate piece).
// The saved state is GET api/chat/sidebar-state -> { flags: { showAllChats, showMinis }, warning }. This file decides what the screen does with
// it, as pure functions plus one function that applies the result to the page root. Node-testable (test/sidebar-flags.test.mjs).
//   Show all chats off  -> the toolbar and the panes are hidden (not unmounted: a reply being written keeps arriving) and one line says why.
//   Show minis off      -> the mini row and its tiles are hidden.
// A state that cannot be read shows every chat and says so on the page; it never hides anything on a guess.

export const DEFAULT_FLAGS = Object.freeze({ showAllChats: true, showMinis: true });
export const HIDDEN_CLASS = 'chats-hidden';
export const MINIS_HIDDEN_CLASS = 'minis-hidden';
export const NOTICE_CLASS = 'chat-flags-notice';

export function flagsFromResponse(status, body) {
  const f = body && typeof body === 'object' ? body.flags : null;
  if (status === 200 && f && typeof f.showAllChats === 'boolean' && typeof f.showMinis === 'boolean') {
    const warning = typeof body.warning === 'string' && body.warning ? body.warning : null;
    return { flags: { showAllChats: f.showAllChats, showMinis: f.showMinis }, note: warning };
  }
  const why = status ? 'HTTP ' + status : 'no answer from the chat plugin';
  return { flags: { ...DEFAULT_FLAGS }, note: 'Could not read the show/hide setting (' + why + '); every chat is shown.' };
}

export function noticeText(flags, note) {
  const parts = [];
  if (flags && flags.showAllChats === false) parts.push('All chats are hidden. Use Show chats on the dashboard to bring them back.');
  if (note) parts.push(note);
  return parts.length ? parts.join(' ') : null;
}

// Apply to the page root: two classes and one notice line. `doc` makes the notice element when the root has none yet.
export function applyFlags(root, flags, note, doc) {
  if (!root) return;
  root.classList.toggle(HIDDEN_CLASS, flags.showAllChats === false);
  root.classList.toggle(MINIS_HIDDEN_CLASS, flags.showMinis === false);
  const text = noticeText(flags, note);
  let el = root.querySelector('.' + NOTICE_CLASS);
  if (!el && text !== null) {
    el = doc.createElement('div');
    el.className = NOTICE_CLASS;
    root.appendChild(el);
  }
  if (!el) return;
  el.textContent = text === null ? '' : text;
  el.hidden = text === null;
}
