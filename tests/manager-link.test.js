// static/manager-link.js: the per-chat Talk-to-me toggle (FF-19). Run: node --test tests/manager-link.test.js
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { ManagerLink, NOTE_MS, NOTE_NOT_SAVED, NOTE_NOT_TOLD } from '../static/manager-link.js';

// Minimal fake DOM: only what ManagerLink touches.
function fakeEl(tag) {
  return {
    tag, children: [], attrs: {}, listeners: {}, textContent: '', disabled: false, hidden: false,
    setAttribute(k, v) { this.attrs[k] = String(v); },
    addEventListener(type, fn) { this.listeners[type] = fn; },
    appendChild(c) { this.children.push(c); return c; },
  };
}
function fakeSlot() {
  const slot = fakeEl('span');
  slot.ownerDocument = { createElement: (tag) => fakeEl(tag) };
  return slot;
}

// Fake timers: records one-shot timers and lets the test fire them by hand.
function fakeTimers() {
  const pending = [];
  return {
    pending,
    setTimer(fn, ms) { const t = { fn, ms }; pending.push(t); return t; },
    clearTimer(t) { const i = pending.indexOf(t); if (i >= 0) pending.splice(i, 1); },
  };
}

// Fake fetch: records each call; the handler decides the response.
function fakeFetch(handler) {
  const calls = [];
  const f = (url, opts = {}) => {
    calls.push({ url, method: opts.method || 'GET', body: opts.body });
    return handler(url, opts);
  };
  f.calls = calls;
  return f;
}
function jsonRes(body, ok = true) {
  return { ok, json: async () => body };
}
function deferred() {
  let resolve;
  const promise = new Promise((r) => { resolve = r; });
  return { promise, resolve };
}

test('a failed PATCH puts the switch back and shows the note for 5 seconds', async () => {
  const timers = fakeTimers();
  const fetchImpl = fakeFetch(async (url, opts) => (
    opts.method === 'PATCH' ? jsonRes({ ok: false, error: 'disk' }, false) : jsonRes({ ok: true, connected: true })
  ));
  const ml = new ManagerLink(fakeSlot(), { fetchImpl, setTimer: timers.setTimer, clearTimer: timers.clearTimer });
  await ml.load('A');
  await ml.toggle();
  assert.equal(ml.connected, true);
  assert.equal(ml.note, NOTE_NOT_SAVED);
  assert.equal(timers.pending.length, 1);
  assert.equal(timers.pending[0].ms, NOTE_MS);
  assert.equal(NOTE_MS, 5000);
  timers.pending[0].fn();
  assert.equal(ml.note, '');
});

test('a summary still waiting (told:false) shows "Manager not told" and no timer clears it', async () => {
  const timers = fakeTimers();
  const fetchImpl = fakeFetch(async (url, opts) => (
    opts.method === 'PATCH'
      ? jsonRes({ ok: true, connected: true, told: false })
      : jsonRes({ ok: true, connected: false, told: true })
  ));
  const ml = new ManagerLink(fakeSlot(), { fetchImpl, setTimer: timers.setTimer, clearTimer: timers.clearTimer });
  await ml.load('A');
  await ml.toggle();
  assert.equal(ml.noteEl.textContent, NOTE_NOT_TOLD);
  assert.equal(ml.noteEl.hidden, false);
  assert.equal(timers.pending.length, 0);
});

test('after clear() a tap sends no PATCH and the button is disabled', async () => {
  const timers = fakeTimers();
  const fetchImpl = fakeFetch(async () => jsonRes({ ok: true, connected: true }));
  const ml = new ManagerLink(fakeSlot(), { fetchImpl, setTimer: timers.setTimer, clearTimer: timers.clearTimer });
  await ml.load('A');
  ml.clear();
  await ml.toggle();
  assert.equal(fetchImpl.calls.filter((c) => c.method === 'PATCH').length, 0);
  assert.equal(ml.chatId, null);
  assert.equal(ml.button.disabled, true);
});

test('a save for chat A that ends after chat B is loaded leaves B\'s button enabled', async () => {
  const patchA = deferred();
  const fetchImpl = fakeFetch(async (url, opts) => {
    if (opts.method === 'PATCH') return patchA.promise;
    if (url.includes('/A/')) return jsonRes({ ok: true, connected: true });
    return jsonRes({ ok: true, connected: false });
  });
  const timers = fakeTimers();
  const ml = new ManagerLink(fakeSlot(), { fetchImpl, setTimer: timers.setTimer, clearTimer: timers.clearTimer });
  await ml.load('A');
  const tap = ml.toggle();          // PATCH for A is in flight
  await ml.load('B');               // B's GET finishes while A's save is pending
  patchA.resolve(jsonRes({ ok: true, connected: false }));
  await tap;                        // A's save ends after B is the bound chat
  assert.equal(ml.chatId, 'B');
  assert.equal(ml.button.disabled, false);
  assert.equal(ml.connected, false);
});

test('a failed first read is read again when the same chat is loaded', async () => {
  let n = 0;
  const fetchImpl = fakeFetch(async () => {
    n += 1;
    return n === 1 ? jsonRes({ ok: false }, false) : jsonRes({ ok: true, connected: true });
  });
  const ml = new ManagerLink(fakeSlot(), { fetchImpl, ...fakeTimers() });
  await ml.load('A');
  assert.equal(ml.readOk, false);
  assert.equal(ml.button.disabled, true);
  await ml.load('A');
  assert.equal(ml.readOk, true);
  assert.equal(ml.connected, true);
  assert.equal(fetchImpl.calls.length, 2);
});

const chatSrc = readFileSync(fileURLToPath(new URL('../static/chat.js', import.meta.url)), 'utf8');

function methodBody(src, header) {
  const start = src.indexOf(header);
  assert.ok(start >= 0, `missing ${header}`);
  const end = src.indexOf('\n  }\n', start);
  return src.slice(start, end);
}

test('chat.js: loadManagerLink is called inside the changed-chat block of setSession', () => {
  const body = methodBody(chatSrc, '  setSession(session) {');
  const changed = body.indexOf('if (prevId !== this.sessionId) {');
  assert.ok(changed >= 0, 'changed-chat block present');
  const blockEnd = body.indexOf('\n    }', changed);
  const call = body.indexOf('this.loadManagerLink();');
  assert.ok(call > changed && call < blockEnd, 'call sits inside the changed-chat block');
});

test('chat.js: startNew reaches loadManagerLink through setSession', () => {
  const body = methodBody(chatSrc, '  async startNew() {');
  assert.ok(body.includes('this.setSession(body);'), 'startNew sets the new chat through setSession');
  const setBody = methodBody(chatSrc, '  setSession(session) {');
  assert.ok(setBody.includes('this.loadManagerLink();'), 'setSession loads the manager link');
});
