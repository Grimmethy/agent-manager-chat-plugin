// static/manager-link.js: the per-chat "Talk to me" toggle (FF-19). It reads and sets
// GET/PATCH /api/chat/<id>/manager-link. Event-driven only: it reads when a chat is set
// (chat.js setSession) and writes on a tap. The one setTimeout clears the failure note.
// Run: node --test tests/manager-link.test.js

export const NOTE_MS = 5000;
export const NOTE_NOT_SAVED = 'Not saved -- the switch went back';
export const NOTE_NOT_TOLD = 'Manager not told';

export function linkUrl(chatId) {
  return `api/chat/${encodeURIComponent(chatId)}/manager-link`;
}

export class ManagerLink {
  constructor(slot, { fetchImpl, setTimer, clearTimer } = {}) {
    this.fetch = fetchImpl || ((url, opts) => fetch(url, opts));
    this.setTimer = setTimer || ((fn, ms) => setTimeout(fn, ms));
    this.clearTimer = clearTimer || ((t) => clearTimeout(t));
    this.chatId = null;   // the chat this toggle is bound to
    this.connected = false;
    this.readOk = false;  // the flag for chatId was read successfully
    this.saving = false;  // one PATCH at a time, for any chat
    this.note = '';
    this.noteTimer = null;
    this.told = true;  // false while a summary is waiting for the manager
    const doc = slot.ownerDocument;
    this.button = doc.createElement('button');
    this.button.setAttribute('type', 'button');
    this.button.setAttribute('role', 'switch');
    this.button.setAttribute('class', 'secondary chat-manager-link-btn');
    this.button.addEventListener('click', () => this.toggle());
    this.noteEl = doc.createElement('span');
    this.noteEl.setAttribute('role', 'status');
    this.noteEl.setAttribute('class', 'chat-manager-link-note');
    slot.appendChild(this.button);
    slot.appendChild(this.noteEl);
    this.clear();
  }

  // Unbind from any chat: no id, no note, button disabled. A tap then sends nothing.
  clear() {
    this.chatId = null;
    this.connected = false;
    this.readOk = false;
    this.told = true;
    this.note = '';
    if (this.noteTimer) this.clearTimer(this.noteTimer);
    this.noteTimer = null;
    this.draw();
  }

  // Read the flag for a chat. A same-chat call does nothing once the flag has been read;
  // after a failed read it reads again.
  async load(chatId) {
    if (!chatId) { this.clear(); return; }
    if (chatId === this.chatId && this.readOk) return;
    if (chatId !== this.chatId) {
      this.chatId = chatId;
      this.connected = false;
      this.readOk = false;
      this.told = true;
      this.note = '';
    }
    this.draw();
    let body = null;
    try {
      const res = await this.fetch(linkUrl(chatId));
      body = await res.json();
      if (!res.ok || body.ok !== true || typeof body.connected !== 'boolean') body = null;
    } catch (e) {
      body = null;
    }
    if (chatId !== this.chatId) return;  // a different chat was set meanwhile
    if (body) {
      this.readOk = true;
      this.connected = body.connected;
      this.told = body.told !== false;
    }
    this.draw();
  }

  // A tap: flip the switch, PATCH it. On failure, put it back and show a note for NOTE_MS.
  async toggle() {
    if (!this.chatId || !this.readOk || this.saving) return;
    const id = this.chatId;
    const was = this.connected;
    const want = !was;
    this.saving = true;
    this.connected = want;
    this.draw();
    let ok = false;
    let body = null;
    try {
      const res = await this.fetch(linkUrl(id), {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ connected: want }),
      });
      body = await res.json();
      ok = res.ok && body.ok === true;
    } catch (e) {
      ok = false;
    }
    this.saving = false;
    if (id !== this.chatId) {
      // The chat changed during the save: the new chat's flag is not ours to touch.
      // Redraw so its button is enabled again.
      this.draw();
      return;
    }
    if (ok) this.told = body.told !== false;
    if (!ok) {
      this.connected = was;
      this.note = NOTE_NOT_SAVED;
      this.armNote();
    }
    this.draw();
  }

  armNote() {
    if (this.noteTimer) this.clearTimer(this.noteTimer);
    this.noteTimer = this.setTimer(() => {
      this.noteTimer = null;
      this.note = '';
      this.draw();
    }, NOTE_MS);
  }

  draw() {
    const b = this.button;
    const bound = this.chatId !== null;
    const on = bound && this.readOk && this.connected;
    b.disabled = !bound || !this.readOk || this.saving;
    b.setAttribute('aria-checked', on ? 'true' : 'false');
    b.textContent = !bound ? 'Talk to me'
      : !this.readOk ? 'Talk to me (unavailable)'
      : on ? 'Talks to the manager' : 'Owner only';
    const text = this.note || (this.told ? '' : NOTE_NOT_TOLD);
    this.noteEl.textContent = text;
    this.noteEl.hidden = !text;
  }
}
