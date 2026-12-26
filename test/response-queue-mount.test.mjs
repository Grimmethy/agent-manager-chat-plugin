import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { mountPanel, UNAVAILABLE_TEXT } from '../static/response-queue-mount.js';
import * as view from '../static/response-queue-view.js';

const read = (p) => readFileSync(fileURLToPath(new URL(p, import.meta.url)), 'utf8');

function memoryStorage(init) {
  const m = new Map(Object.entries(init || {}));
  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => { m.set(k, String(v)); } };
}
const phone = (q) => ({ matches: true, media: q });
const desktop = (q) => ({ matches: false, media: q });

function fakeDoc() {
  const node = { innerHTML: '', textContent: '', listeners: {}, addEventListener(t, f) { this.listeners[t] = f; } };
  return {
    node,
    querySelector: () => node,
    addEventListener() {},
    body: {},
  };
}

test('readOpenSetting: phone closed, desktop open, stored value wins', () => {
  assert.equal(view.readOpenSetting(memoryStorage(), phone), false);
  assert.equal(view.readOpenSetting(memoryStorage(), desktop), true);
  assert.equal(view.readOpenSetting(memoryStorage({ 'response-queue-open': '1' }), phone), true);
  assert.equal(view.readOpenSetting(memoryStorage({ 'response-queue-open': '0' }), desktop), false);
});

test('a failed load renders the Retry button', async () => {
  const doc = fakeDoc();
  const fetchFn = async () => ({ ok: false, status: 500, json: async () => ({}) });
  await mountPanel({ doc, fetchFn, storage: memoryStorage(), matchMediaFn: phone, loadView: async () => view });
  assert.ok(doc.node.innerHTML.includes('data-action="retry"'));
  assert.ok(!doc.node.innerHTML.includes(' open'));
});

test('a missing view helper renders a one-line message without throwing', async () => {
  const doc = fakeDoc();
  await assert.doesNotReject(mountPanel({ doc, fetchFn: async () => ({}), storage: memoryStorage(), loadView: async () => ({}) }));
  assert.equal(doc.node.textContent, UNAVAILABLE_TEXT);
  const doc2 = fakeDoc();
  await mountPanel({ doc: doc2, fetchFn: async () => ({}), storage: memoryStorage(), loadView: async () => { throw new Error('404'); } });
  assert.equal(doc2.node.textContent, UNAVAILABLE_TEXT);
});

test('no timers, relative paths in the page', () => {
  assert.ok(!/setInterval|setTimeout/.test(read('../static/response-queue-view.js')));
  assert.ok(!/setInterval|setTimeout/.test(read('../static/response-queue-mount.js')));
  const html = read('../templates/chat.html');
  for (const f of ['static/response-queue-view.js', 'static/response-queue-mount.js', 'static/response-queue-view.css']) {
    assert.ok(html.includes('="' + f + '"'), f);
    assert.ok(!html.includes('="/' + f));
  }
});

test('renderPanel: an empty queue says so and a closed setting stays closed', () => {
  const html = view.renderPanel({ ok: true, items: [] }, false);
  assert.ok(html.startsWith('<details class="rq-panel">'));
  assert.ok(html.includes('0 waiting'));
  assert.ok(html.includes('Nothing waiting'));
});

test('renderPanel: each row shows its kind and who it waits on, and the open flag is honoured', () => {
  const html = view.renderPanel({ ok: true, items: [{ kind: 'role-question', holder: 'Ann', since: '10:00' }, { kind: 'answer', chatId: 7 }] }, true);
  assert.ok(html.startsWith('<details class="rq-panel" open>'));
  assert.ok(html.includes('2 waiting'));
  assert.ok(html.includes('<span class="rq-kind">role-question</span><span class="rq-waits">Ann</span>'));
  assert.ok(html.includes('<span class="rq-kind">answer</span><span class="rq-waits">chat 7</span>'));
});

test('renderPanel: row text is escaped, so a hostile kind cannot inject markup', () => {
  const html = view.renderPanel({ ok: true, items: [{ kind: '<img src=x>' }] }, false);
  assert.ok(!html.includes('<img'));
  assert.ok(html.includes('&lt;img src=x&gt;'));
});

test('loadQueue: asks the relative api path and reads the queue wrapper', async () => {
  const calls = [];
  const fetchFn = async (url) => { calls.push(url); return { ok: true, status: 200, json: async () => ({ queue: [{ kind: 'x' }] }) }; };
  const r = await view.loadQueue(fetchFn);
  assert.deepEqual(calls, ['api/response-queue']);
  assert.equal(r.ok, true);
  assert.equal(r.items.length, 1);
});

test('loadQueue: a non-OK response reports its status instead of throwing', async () => {
  assert.deepEqual(await view.loadQueue(async () => ({ ok: false, status: 503 })), { ok: false, reason: 'Server returned 503' });
});

test('the page template has the mount point and the fallback onerror on the mount script', () => {
  const html = read('../templates/chat.html');
  assert.ok(html.includes('<div class="rq-mount"></div>'));
  assert.ok(html.includes('src="static/response-queue-mount.js" onerror='));
  assert.ok(html.includes("textContent='Response queue unavailable - reload to retry.'"));
});

test('mount: queued rows reach the page, and a toggle is remembered', async () => {
  const doc = fakeDoc();
  const storage = memoryStorage();
  const fetchFn = async () => ({ ok: true, status: 200, json: async () => ({ queue: [{ kind: 'role-question', holder: 'Ann' }] }) });
  await mountPanel({ doc, fetchFn, storage, matchMediaFn: desktop, loadView: async () => view });
  assert.ok(doc.node.innerHTML.includes('<span class="rq-waits">Ann</span>'));
  doc.node.listeners.toggle({ target: { tagName: 'DETAILS', open: false } });
  assert.equal(view.readOpenSetting(storage, desktop), false);
});

test('mount behind the plugin proxy asks the dashboard /api/response-queue', async () => {
  const doc = fakeDoc();
  const storage = memoryStorage();
  const calls = [];
  const fetchFn = async (url) => { calls.push(url); return { ok: true, status: 200, json: async () => ({ queue: [] }) }; };
  const fakeWin = { location: { pathname: '/api/plugins/agent-manager-chat-plugin/proxy/chat' } };
  await mountPanel({ doc, fetchFn, storage, matchMediaFn: desktop, loadView: async () => view, win: fakeWin });
  assert.deepEqual(calls, ['/api/response-queue']);
});

test('mount on a plain page keeps the relative api/response-queue address', async () => {
  const doc = fakeDoc();
  const storage = memoryStorage();
  const calls = [];
  const fetchFn = async (url) => { calls.push(url); return { ok: true, status: 200, json: async () => ({ queue: [] }) }; };
  const fakeWin = { location: { pathname: '/chat' } };
  await mountPanel({ doc, fetchFn, storage, matchMediaFn: desktop, loadView: async () => view, win: fakeWin });
  assert.deepEqual(calls, ['api/response-queue']);
});

test('mount: a failed fetch renders the unavailable state with Retry', async () => {
  const doc = fakeDoc();
  const fetchFn = async () => ({ ok: false, status: 500 });
  await mountPanel({ doc, fetchFn, storage: memoryStorage(), matchMediaFn: phone, loadView: async () => view });
  assert.ok(doc.node.innerHTML.includes('data-action="retry"'));
  assert.ok(doc.node.innerHTML.includes('unavailable'));
  assert.ok(!doc.node.innerHTML.includes(' open'));
});
