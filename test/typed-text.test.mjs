import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createTypedText } from '../static/typed-text.js';

const src = readFileSync(new URL('../static/chat.js', import.meta.url), 'utf8');
const multi = readFileSync(new URL('../static/multi-chat.js', import.meta.url), 'utf8');

// Runs the page's own loadSession on a stand-in pane, so the wiring is tested and not only the store.
function paneClass(store, sessions) {
  const start = src.indexOf('  async loadSession(id) {');
  const body = src.slice(start, src.indexOf('\n  }\n', start) + 4);
  const make = new Function('typedText', 'fetchJson', 'showToast', 'statusFromError', `return class { ${body}
    setSession(s) { this.session = s; this.sessionId = s ? s.id : null; } noteConnection() {} render() {} }`);
  return make(store, async (url) => {
    const id = decodeURIComponent(url.split('/').pop());
    if (!sessions.includes(id)) throw new Error('HTTP 404');
    return { id };
  }, () => {}, () => 404);
}

function mount(Pane) {
  const pane = new Pane();
  pane.sessionId = null;
  pane.isSending = false;
  pane.input = { value: '' };
  return pane;
}

test('text typed in a chat is back after the page mounts its pane again', async () => {
  const store = createTypedText();
  const Pane = paneClass(store, ['a', 'b']);
  store.keep('a', 'half a message');
  const again = mount(Pane);
  await again.loadSession('a');
  assert.equal(again.input.value, 'half a message');
});

test('each chat keeps its own text, and text of one chat never shows in another', async () => {
  const store = createTypedText();
  const pane = mount(paneClass(store, ['a', 'b']));
  await pane.loadSession('a');
  pane.input.value = 'for a';
  store.keep('a', 'for a');
  await pane.loadSession('b');
  assert.equal(pane.input.value, '');
  await pane.loadSession('a');
  assert.equal(pane.input.value, 'for a');
});

test('loading the same chat again, or failing to load one, leaves the box as it is', async () => {
  const pane = mount(paneClass(createTypedText(), ['a']));
  await pane.loadSession('a');
  pane.input.value = 'still typing';
  await pane.loadSession('a');
  assert.equal(pane.input.value, 'still typing');
  assert.equal(await pane.loadSession('gone'), false);
  assert.equal(pane.input.value, 'still typing');
});

test('text typed before any chat was shown stays, unless the chat has its own', () => {
  const store = createTypedText();
  assert.equal(store.open('a', null, 'early'), 'early');
  store.keep('a', 'own');
  assert.equal(store.open('a', null, 'early'), 'own');
});

test('an emptied box forgets the text, and no chat id keeps nothing', () => {
  const store = createTypedText();
  store.keep('a', 'x');
  store.keep('a', '');
  assert.equal(store.open('a', 'b', ''), '');
  store.keep(null, 'y');
  assert.equal(store.open(null, 'b', ''), '');
});

test('a refused message kept with keep comes back on the next open of that chat', () => {
  const store = createTypedText();
  store.keep('a', 'refused message');
  assert.equal(store.open('a', 'b', ''), 'refused message');
  assert.equal(store.open('b', 'a', ''), '');
});

test('the page keeps what is typed, forgets it when it is sent or asked up, and keeps a refused message', () => {
  assert.ok(src.includes("import { typedText } from \"./typed-text.js\";"));
  assert.ok(src.includes("this.input.addEventListener('input', () => typedText.keep(this.sessionId, this.input.value));"));
  assert.ok(src.includes("this.input.value = '';\n    typedText.keep(session.id, '');\n    this.input.disabled = true;"));
  assert.ok(src.includes("this.input.value = '';\n      typedText.keep(this.sessionId, '');"));
  assert.ok(src.includes("this.input.value = message;\n        typedText.keep(session.id, message);"));
});

test('a pane built by render() with an existing chat id gets its text back at construction', () => {
  assert.ok(src.includes('initialSessionId = null } = {}) {'));
  assert.ok(src.includes("this.input.value = typedText.open(this.initialSessionId, null, '');"));
  assert.ok(multi.includes('initialSessionId: isNew ? null : id'));
});

// The truth table of open(): the stored text, the previous chat and the typed text each decide the box.
test('open: stored text wins; a previous chat blanks an unsaved box; otherwise typed text stays', () => {
  const store = createTypedText();
  store.keep('a', 'own');
  assert.equal(store.open('a', null, 'early'), 'own');
  assert.equal(store.open('a', 'b', 'early'), 'own');
  assert.equal(store.open('a', 'b', ''), 'own');
  assert.equal(store.open('c', null, 'early'), 'early');
  assert.equal(store.open('c', 'b', 'early'), '');
  assert.equal(store.open('c', null, ''), '');
  assert.equal(store.open('c', null, undefined), '');
  assert.equal(store.open('c', 'b', undefined), '');
});

test('keep: without a chat id nothing is kept, and empty text forgets only that chat', () => {
  const store = createTypedText();
  store.keep(null, 'lost');
  assert.equal(store.open(null, null, ''), '');
  store.keep('a', 'one');
  store.keep('b', 'two');
  store.keep('a', '');
  assert.equal(store.open('a', null, ''), '');
  assert.equal(store.open('b', null, ''), 'two');
});

// Runs the page's own setSession on a stand-in pane; the methods it calls are stubbed out.
const setSessionBody = (() => {
  const start = src.indexOf('  setSession(session) {');
  return src.slice(start, src.indexOf('\n  }\n', start) + 4);
})();
function sessionPane() {
  const Pane = new Function(`return class { ${setSessionBody}
    readRounds() {} setSwapOpen() {} setAnswering() {} renderQuestions() {} refreshQuestions() {}
    loadManagerLink() {} setHandbackStatus() {} renderHandbacks() {} drawHandlerPage() {} onSessionChange() {} }`)();
  const pane = new Pane();
  pane.sessionId = null;
  pane.session = null;
  pane.handbackInput = { value: '' };
  return pane;
}

test('setSession: a finished turn keeps its failed and cancelled rows only for the same chat', () => {
  const pane = sessionPane();
  pane.setSession({ id: 'a', waitingMessages: [{ state: 'failed', text: 'x' }, { state: 'queued' }, { state: 'cancelled', text: 'y' }] });
  pane.setSession({ id: 'a' });
  assert.deepEqual(pane.session.waitingMessages, [{ state: 'failed', text: 'x' }, { state: 'cancelled', text: 'y' }]);
  pane.setSession({ id: 'b' });
  assert.equal(pane.session.waitingMessages, undefined);
});

test('setSession: a pending swap offer and the hand-back box survive a reload, but not a switch to another chat', () => {
  const pane = sessionPane();
  pane.setSession({ id: 'a' });
  pane.pendingSwapOffer = { to: 'x' };
  pane.handbackInput.value = 'typed back';
  pane.setSession({ id: 'a' });
  assert.deepEqual(pane.pendingSwapOffer, { to: 'x' });
  assert.equal(pane.handbackInput.value, 'typed back');
  pane.setSession({ id: 'b' });
  assert.equal(pane.pendingSwapOffer, null);
  assert.equal(pane.handbackInput.value, '');
});
