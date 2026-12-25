import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { drawHandlerBlock, noteHandlerToggle, resolveHandlerPage } from '../static/handler-page.js';

const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');

// Minimal host stub: innerHTML plus a querySelector that returns one details stub when the html has one.
function makeHost() {
  const host = {
    details: null,
    _html: '',
    get innerHTML() { return this._html; },
    set innerHTML(v) {
      this._html = v;
      this.details = v.includes('<details class="handler-page"') ? { open: false, matches: (s) => s === 'details.handler-page' } : null;
    },
    querySelector() { return this.details; },
  };
  return host;
}

test('block drawn when handlerPage present, host emptied when absent', () => {
  const host = makeHost();
  const map = new Map();
  drawHandlerBlock(host, { text: 'hi' }, esc, 's1', map);
  assert.ok(host.innerHTML.includes('<details class="handler-page"'));
  drawHandlerBlock(host, undefined, esc, 's1', map);
  assert.equal(host.innerHTML, '');
});

test('open state restored for same session, closed for another', () => {
  const host = makeHost();
  const map = new Map();
  drawHandlerBlock(host, { text: 'hi' }, esc, 's1', map);
  host.details.open = true;
  noteHandlerToggle(map, 's1', host.details);
  drawHandlerBlock(host, { text: 'hi' }, esc, 's1', map);
  assert.equal(host.details.open, true);
  drawHandlerBlock(host, { text: 'hi' }, esc, 's2', map);
  assert.equal(host.details.open, false);
});

test('a throwing builder leaves the host empty and does not propagate', () => {
  const host = makeHost();
  host.innerHTML = 'old';
  assert.doesNotThrow(() => drawHandlerBlock(host, { text: 'x' }, null, 's1', new Map()));
  assert.equal(host.innerHTML, '');
});

test('chat.js wires the host above the transcript and calls drawHandlerPage on load and after a turn', () => {
  const src = readFileSync(new URL('../static/chat.js', import.meta.url), 'utf8');
  assert.ok(src.indexOf('chat-handler-host') < src.indexOf('chat-transcript-host'));
  assert.ok(src.includes('this.drawHandlerPage(session);'));
  assert.ok(!src.includes('this.drawHandlerPage(this.session);'));
  const html = readFileSync(new URL('../templates/chat.html', import.meta.url), 'utf8');
  assert.ok(html.indexOf('static/chat.css') < html.indexOf('static/handler-page.css'));
});

test('cletus-handler session without handlerPage: exactly one read, and its handlerPage is drawn', async () => {
  let reads = 0;
  const readChat = async (id) => { reads++; assert.equal(id, 's9'); return { id: 's9', handlerPage: { page: 'persona', errors: [], waiting: [] } }; };
  const r = await resolveHandlerPage({ id: 's9', profession: 'cletus-handler' }, readChat, () => true);
  assert.equal(reads, 1);
  assert.deepEqual(r, { handlerPage: { page: 'persona', errors: [], waiting: [] } });
});

test('chat switched during the read is not drawn into', async () => {
  const readChat = async () => ({ handlerPage: { page: 'persona' } });
  const r = await resolveHandlerPage({ id: 's9', profession: 'cletus-handler' }, readChat, () => false);
  assert.equal(r, null);
});

test('another profession triggers no read and clears the block', async () => {
  let reads = 0;
  const readChat = async () => { reads++; return {}; };
  const r = await resolveHandlerPage({ id: 's1', profession: 'coder' }, readChat, () => true);
  assert.equal(reads, 0);
  assert.deepEqual(r, { handlerPage: null });
});

test('a session that carries handlerPage is drawn without any read', async () => {
  let reads = 0;
  const readChat = async () => { reads++; return {}; };
  const hp = { page: 'p', errors: [], waiting: [] };
  const r = await resolveHandlerPage({ id: 's1', profession: 'cletus-handler', handlerPage: hp }, readChat, () => true);
  assert.equal(reads, 0);
  assert.deepEqual(r, { handlerPage: hp });
});

test('a failed read rejects so the caller keeps the block already shown', async () => {
  const readChat = async () => { throw new Error('down'); };
  await assert.rejects(resolveHandlerPage({ id: 's9', profession: 'cletus-handler' }, readChat, () => true), /down/);
});
