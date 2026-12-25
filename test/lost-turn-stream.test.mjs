// A reply stream that stops without its `final` frame (the chat service restarted) must show a failed turn, not a blank answer.
// static/chat.js is a browser script, so the send() method is lifted out of the file and run against stand-ins.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
import { createIdleGuard, STREAM_STALL_MESSAGE } from '../static/stream-idle.js';

const src = readFileSync(new URL('../static/chat.js', import.meta.url), 'utf8');
const start = src.indexOf('  async send() {');
const end = src.indexOf('  async toggleReserve() {');
assert.ok(start !== -1 && end > start, 'send() must be followed by toggleReserve() in static/chat.js');
const sendSource = src.slice(start, end);

async function runSend(frames) {
  const toasts = [];
  const shown = [];
  let pending = frames.map((f) => new TextEncoder().encode(`data: ${JSON.stringify(f)}\n\n`));
  const context = {
    TextDecoder,
    AbortController,
    createIdleGuard,
    STREAM_STALL_MESSAGE,
    encodeURIComponent,
    runStore: { started() {}, finished() {}, sawStopped() {} },
    showToast: (text) => toasts.push(text),
    statusFromError: () => 502,
    // The service is still down when the browser tries to re-read the chat.
    fetchJson: async () => { throw new Error('HTTP 502'); },
    fetch: async () => ({
      ok: true,
      status: 200,
      body: {
        getReader: () => ({
          read: async () => (pending.length
            ? { done: false, value: pending.shift() }
            : { done: true }),
        }),
      },
    }),
  };
  const send = vm.runInNewContext(`({ ${sendSource} })`, context).send;
  const session = { id: 'chat-x', transcript: [] };
  const panel = {
    session,
    input: { value: 'What is P-1?' },
    sendBtn: {},
    render() {},
    renderRunControls() {},
    noteConnection() {},
    onSessionChange() {},
    refreshQuestions() {},
    setSession(s) { shown.push(s); this.session = s; },
  };
  await send.call(panel);
  return { session: panel.session, toasts, shown, panel };
}

test('a stream that ends with no final frame shows the failure and keeps the message', async () => {
  const { session, toasts } = await runSend([]);
  const [user, reply] = session.transcript;
  assert.equal(user.text, 'What is P-1?');
  assert.equal(reply.error, true);
  assert.match(reply.text, /^Error: the reply stopped before the turn finished/);
  assert.equal(toasts.length, 1);
});

test('a turn that ends with its final frame shows the stored session and no error', async () => {
  const stored = { id: 'chat-x', transcript: [{ role: 'assistant', text: 'P-1 is triggers.' }] };
  const { shown, toasts } = await runSend([{ type: 'final', session: stored }]);
  assert.equal(shown.length, 1);
  assert.equal(shown[0].transcript[0].text, 'P-1 is triggers.');
  assert.equal(toasts.length, 0);
});
