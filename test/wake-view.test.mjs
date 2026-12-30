// The self-start switch in a chat's header band: its wording, and the real methods of static/chat.js run against a small stand-in page.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { wakeBand, wakeOutcome } from '../static/wake-view.js';

const chatJs = readFileSync(fileURLToPath(new URL('../static/chat.js', import.meta.url)), 'utf8');
const method = (name) => {
  const start = chatJs.indexOf('\n  ' + name + '(');
  assert.ok(start > 0, name + ' exists');
  return chatJs.slice(start + 1, chatJs.indexOf('\n  }\n', start) + 4);
};
const element = () => ({ children: [], append(...kids) { this.children.push(...kids); }, appendChild(kid) { this.children.push(kid); } });
const document = { createElement: element };
const calls = [];
let answer;
const fetch = async (url, init) => { calls.push([url, init.method, init.body]); return answer(); };
const Pane = new Function('wakeBand', 'wakeOutcome', 'document', 'fetch', `return class {\n${method('appendWakeControl')}\n${method('async toggleWake')}\n};`)(
  wakeBand, wakeOutcome, document, fetch);
const pane = (session) => Object.assign(new Pane(), {
  sessionId: 'chat-1', session, wakeBusy: false, wakeNote: '', drawn: [], noteConnection() {},
  renderEditsBand() { this.bandEl = element(); this.appendWakeControl(); this.drawn.push(this.bandEl.children.map((c) => c.textContent)); },
});
const json = (status, body) => () => ({ status, json: async () => body });

test('only a stored true counts as on, and a closed or missing chat shows nothing', () => {
  assert.equal(wakeBand({ status: 'active', wakeOnEvents: true }).buttonLabel, 'Turn self-start off');
  for (const value of [undefined, false, 'true', 1]) assert.equal(wakeBand({ status: 'active', wakeOnEvents: value }).buttonLabel, 'Turn self-start on');
  assert.equal(wakeBand(null).show, false);
  assert.equal(wakeBand({ status: 'ended', wakeOnEvents: true }).show, false);
});

test('a press sends the flipped state once and shows the new one', async () => {
  calls.length = 0;
  const p = pane({ status: 'active', wakeOnEvents: true });
  answer = json(200, { ok: true, wakeOnEvents: false });
  await Promise.all([p.toggleWake(), p.toggleWake()]);
  assert.deepEqual(calls, [['api/chat/chat-1/wake-on-events', 'PATCH', '{"on":false}']]);
  assert.deepEqual(p.drawn.at(-1), ['Starts only when written to', 'Turn self-start on']);
  assert.equal(p.bandEl.children[1].disabled, false);
});

test('a refusal keeps the state and says why; no answer does too', async () => {
  const p = pane({ status: 'active', wakeOnEvents: true });
  answer = json(409, { ok: false, error: 'A turn is running in this chat.' });
  await p.toggleWake();
  assert.deepEqual(p.drawn.at(-1), ['Starts by itself for stuck critical work', 'Turn self-start off', 'Self-start not changed: A turn is running in this chat.']);
  answer = () => { throw new Error('down'); };
  await p.toggleWake();
  assert.match(p.drawn.at(-1)[2], /no answer from the chat plugin/);
  assert.equal(p.session.wakeOnEvents, true);
});

test('an answer that comes after another chat was opened changes nothing there', async () => {
  const other = { status: 'active' };
  const p = pane({ status: 'active' });
  answer = () => { p.sessionId = 'chat-2'; p.session = other; return json(200, { ok: true, wakeOnEvents: true })(); };
  await p.toggleWake();
  assert.equal(other.wakeOnEvents, undefined);
  assert.equal(p.drawn.length, 1);
});

test('the band draws the switch and its button reaches toggleWake', () => {
  assert.match(method('renderEditsBand'), /this\.appendWakeControl\(\);/);
  assert.match(chatJs, /closest\('\.chat-wake-btn'\)\) this\.toggleWake\(\)/);
});
