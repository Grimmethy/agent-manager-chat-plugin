import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import {
  itemsOf, waitsOn, loadQueue, renderPanel, readOpenSetting, writeOpenSetting, queueUrl,
} from '../static/response-queue-view.js';

const fixture = JSON.parse(
  readFileSync(fileURLToPath(new URL('./fixtures/response-queue.json', import.meta.url)), 'utf8'),
);

function fakeFetch(body, status = 200) {
  return async () => ({ ok: status >= 200 && status < 300, status, json: async () => body });
}

function memoryStorage() {
  const m = new Map();
  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => { m.set(k, String(v)); } };
}

const blockedStorage = {
  getItem() { throw new Error('denied'); },
  setItem() { throw new Error('denied'); },
};

test('queueUrl uses the root address only behind the plugin proxy', () => {
  assert.equal(queueUrl('/api/plugins/agent-manager-chat-plugin/proxy/chat'), '/api/response-queue');
  assert.equal(queueUrl('/chat'), 'api/response-queue');
  assert.equal(queueUrl(undefined), 'api/response-queue');
});

test('a not-ok read still resolves to the error text', async () => {
  const state = await loadQueue(fakeFetch({}, 500), '/chat');
  assert.equal(state.ok, false);
  assert.equal(state.reason, 'Server returned 500');
});

test('itemsOf reads the real {queue:[...]} endpoint shape', () => {
  assert.equal(itemsOf(fixture).length, 2);
  assert.equal(itemsOf({ items: [{ kind: 'x' }] }).length, 1);
  assert.equal(itemsOf(null).length, 0);
});

test('fixture-fed panel renders the rows, not Nothing waiting', async () => {
  const state = await loadQueue(fakeFetch(fixture));
  assert.equal(state.ok, true);
  const html = renderPanel(state, true);
  assert.ok(html.includes('rq-row'));
  assert.ok(html.includes('architect'));
  assert.ok(html.includes('chat 7') || html.includes('chat-7'));
  assert.ok(!html.includes('Nothing waiting'));
});

test('waitsOn: role-question uses holder, answer-awaiting-reply uses chatId', () => {
  assert.equal(waitsOn({ kind: 'role-question', holder: 'architect' }), 'architect');
  assert.equal(waitsOn({ kind: 'answer-awaiting-reply', chatId: 'chat-7' }), 'chat chat-7');
  assert.equal(waitsOn({ kind: 'x' }), '-');
});

test('a failed read shows the reason and a retry button', async () => {
  const state = await loadQueue(fakeFetch({}, 500));
  assert.equal(state.ok, false);
  const html = renderPanel(state, true);
  assert.ok(html.includes('Server returned 500'));
  assert.ok(html.includes('data-action="retry"'));
  assert.ok(!html.includes('Nothing waiting'));
});

test('a network error is caught and shown as a reason', async () => {
  const state = await loadQueue(async () => { throw new Error('offline'); });
  assert.equal(state.ok, false);
  assert.equal(state.reason, 'offline');
  assert.ok(renderPanel(state, true).includes('data-action="retry"'));
});

test('an empty queue renders Nothing waiting', () => {
  const html = renderPanel({ ok: true, items: [] }, false);
  assert.ok(html.includes('Nothing waiting'));
  assert.ok(!html.includes(' open'));
});

test('values are HTML-escaped', () => {
  const html = renderPanel({ ok: true, items: [{ kind: '<img onerror=x>', holder: '"a"&b' }] }, true);
  assert.ok(!html.includes('<img'));
  assert.ok(html.includes('&lt;img'));
  assert.ok(html.includes('&quot;a&quot;&amp;b'));
});

test('blocked storage does not throw and defaults to open', () => {
  assert.equal(readOpenSetting(blockedStorage), true);
  assert.doesNotThrow(() => writeOpenSetting(blockedStorage, false));
});

test('the open or closed choice round-trips through storage', () => {
  const storage = memoryStorage();
  assert.equal(readOpenSetting(storage), true);
  writeOpenSetting(storage, false);
  assert.equal(readOpenSetting(storage), false);
  writeOpenSetting(storage, true);
  assert.equal(readOpenSetting(storage), true);
});
