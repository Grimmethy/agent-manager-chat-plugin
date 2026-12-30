// A send answered 409 "already running" is posted once more with wait:true and one clientId (static/chat.js send() and postWaiting()).
// static/chat.js is a browser script, so the methods are lifted out of the file and run against stand-ins. No live service is reached.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
import { createIdleGuard, STREAM_STALL_MESSAGE } from '../static/stream-idle.js';

const src = readFileSync(new URL('../static/chat.js', import.meta.url), 'utf8');
const postStart = src.indexOf('  async postWaiting(');
const sendStart = src.indexOf('  async send() {');
const toggleStart = src.indexOf('  async toggleReserve() {');
assert.ok(postStart !== -1 && sendStart > postStart && toggleStart > sendStart, 'postWaiting(), send(), toggleReserve() must sit in that order in static/chat.js');
const postSrc = src.slice(postStart, sendStart);
const sendSrc = src.slice(sendStart, toggleStart);
const helpersStart = src.indexOf('function newClientId() {');
const helpersEnd = src.indexOf('function chatRenderTranscript(');
assert.ok(helpersStart !== -1 && helpersEnd > helpersStart, 'newClientId() and waitingRowsHtml() must sit before chatRenderTranscript()');
const helpers = src.slice(helpersStart, helpersEnd);
const methods = `${postSrc}, ${sendSrc}`;

const conflict = { ok: false, status: 409, json: async () => ({ description: 'A reply is already running in this chat. Wait for it, then send again.' }) };
const accepted = { ok: true, status: 202, json: async () => ({ waiting: true }) };

function makePanel(message) {
  return {
    session: { id: 'chat-x', transcript: [] },
    input: { value: message, disabled: false },
    sendBtn: { disabled: false, textContent: '' },
    renders: 0,
    render() { this.renders += 1; },
    renderRunControls() {},
    noteConnection() {},
    onSessionChange() {},
    refreshQuestions() {},
    setSession(s) { this.session = s; },
  };
}

// responses: one entry per fetch call, in order. An Error entry is thrown instead of returned.
async function runSend(message, responses) {
  const calls = [];
  const toasts = [];
  const keeps = [];
  let fetchJsonCalls = 0;
  let n = 0;
  const ctx = {
    TextDecoder,
    AbortController,
    createIdleGuard,
    STREAM_STALL_MESSAGE,
    encodeURIComponent,
    runStore: { started() {}, finished() {}, sawStopped() {} },
    showToast: (t) => toasts.push(t),
    statusFromError: () => 502,
    fetchJson: async () => { fetchJsonCalls += 1; throw new Error('HTTP 502'); },
    fetch: async (url, opts) => {
      calls.push({ url, body: JSON.parse(opts.body) });
      const r = responses[n];
      n += 1;
      if (r instanceof Error) throw r;
      return r;
    },
    typedText: { keep: (id, text) => keeps.push([id, text]) },
    escapeHtml: (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;'),
  };
  const api = vm.runInNewContext(`${helpers}\n({ ${methods}, waitingRowsHtml, newClientId })`, ctx);
  const panel = makePanel(message);
  panel.postWaiting = api.postWaiting;
  await api.send.call(panel);
  return { api, panel, calls, toasts, keeps, fetchJsonCalls: () => fetchJsonCalls };
}

test('409 then 202: the second post carries wait and one clientId, the box empties, the chat shows the waiting row', async () => {
  const { panel, calls, toasts, keeps, fetchJsonCalls } = await runSend('What is P-1?', [conflict, accepted]);
  assert.equal(calls.length, 2);
  assert.deepEqual(calls[0].body, { message: 'What is P-1?' });
  assert.equal(calls[1].body.message, 'What is P-1?');
  assert.equal(calls[1].body.wait, true);
  assert.equal(typeof calls[1].body.clientId, 'string');
  assert.ok(calls[1].body.clientId.length > 0);
  assert.equal(panel.input.value, '');
  assert.equal(panel.session.transcript.length, 0);
  assert.equal(panel.session.waitingMessages.length, 1);
  const row = panel.session.waitingMessages[0];
  assert.equal(row.clientId, calls[1].body.clientId);
  assert.equal(row.text, 'What is P-1?');
  assert.equal(row.state, 'waiting');
  assert.equal(row.error, '');
  assert.equal(toasts.length, 0);
  assert.equal(fetchJsonCalls(), 0);
  assert.ok(panel.renders > 0, 'the chat is redrawn after a 202');
  assert.equal(panel.isSending, false);
  assert.deepEqual(keeps[keeps.length - 1], ['chat-x', '']);
});

test('409 then 500: the text stays in the box and the reason is shown', async () => {
  const failing = { ok: false, status: 500, json: async () => ({ description: 'storage is down' }) };
  const { panel, calls, toasts } = await runSend('What is P-1?', [conflict, failing]);
  assert.equal(calls.length, 2);
  assert.equal(calls[1].body.wait, true);
  assert.ok(calls[1].body.clientId);
  assert.equal(panel.input.value, 'What is P-1?');
  assert.equal(toasts.length, 1);
  assert.ok(toasts[0].includes('storage is down'));
  const reply = panel.session.transcript[panel.session.transcript.length - 1];
  assert.equal(reply.error, true);
  assert.ok(reply.text.includes('storage is down'));
  assert.equal(panel.session.waitingMessages, undefined);
});

test('409 then a thrown network error: the text stays in the box and the reason is shown', async () => {
  const { panel, toasts } = await runSend('What is P-1?', [conflict, new Error('network down')]);
  assert.equal(panel.input.value, 'What is P-1?');
  assert.equal(toasts.length, 1);
  assert.ok(toasts[0].includes('network down'));
});

test('the first post of a message carries neither wait nor clientId', async () => {
  const { calls } = await runSend('hi', [accepted]);
  assert.equal(calls.length, 1);
  assert.deepEqual(calls[0].body, { message: 'hi' });
});

test('waitingRowsHtml shows the text and the reason of waiting, failed and cancelled rows, with no fixed px width', async () => {
  const { api } = await runSend('x', [accepted]);
  const html = api.waitingRowsHtml([
    { clientId: 'a', text: '<b>wait</b>', state: 'waiting', error: '' },
    { clientId: 'b', text: 'failed one', state: 'failed', error: 'boom' },
    { clientId: 'c', text: 'stopped one', state: 'cancelled', error: '' },
  ]);
  assert.ok(html.includes('waiting: will be sent when this reply ends'));
  assert.ok(html.includes('not sent: boom'));
  assert.ok(html.includes('cancelled by Stop'));
  assert.ok(html.includes('&lt;b&gt;wait&lt;/b&gt;'));
  assert.ok(html.includes('overflow-wrap:anywhere'));
  assert.equal(/width:\s*\d+px/.test(html), false);
});
