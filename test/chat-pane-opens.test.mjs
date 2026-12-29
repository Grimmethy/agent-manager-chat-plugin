import test from 'node:test';
import assert from 'node:assert/strict';

// A stand-in for any page element: every property is there and every call answers, so the page's own constructor and build() run whole.
function element() {
  const own = { value: '', textContent: '', children: [], dataset: {}, style: {}, hidden: false };
  const el = new Proxy(function () {}, {
    get: (t, k) => {
      if (k in own) return own[k];
      if (k === Symbol.toPrimitive) return () => '';
      if (k === Symbol.iterator) return function* () {};
      if (k === 'then') return undefined;
      if (k === 'querySelectorAll') return () => [];
      return (own[k] = element());
    },
    set: (t, k, v) => { own[k] = v; return true; },
    apply: () => element(),
  });
  return el;
}

globalThis.document = element();
globalThis.window = element();
globalThis.localStorage = { getItem: () => null, setItem: () => {}, removeItem: () => {} };
globalThis.fetch = async () => ({ ok: true, status: 200, json: async () => ({}) });
const { ChatPane } = await import('../static/chat.js');
const { typedText } = await import('../static/typed-text.js');

test('a pane can be built for a chat, with the text typed for that chat in its box', () => {
  typedText.keep('chat-1', 'half a message');
  const pane = new ChatPane(element(), { initialSessionId: 'chat-1' });
  assert.equal(pane.input.value, 'half a message');
});

test('a pane can be built for a new chat, with an empty box', () => {
  const pane = new ChatPane(element());
  assert.equal(pane.input.value, '');
  assert.equal(new ChatPane(element(), { initialSessionId: 'chat-2' }).input.value, '');
});
