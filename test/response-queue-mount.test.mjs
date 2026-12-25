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
