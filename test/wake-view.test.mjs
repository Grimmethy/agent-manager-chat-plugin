// The self-start switch in a chat's header band: its wording, and the real methods of static/chat.js run against a small stand-in page.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { roundsBand, roundsRefusal, wakeBand, wakeOutcome } from '../static/wake-view.js';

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
const fetch = async (url, init) => { calls.push([url, init && init.method, init && init.body]); return answer(); };
const Pane = new Function('wakeBand', 'wakeOutcome', 'roundsBand', 'roundsRefusal', 'document', 'fetch',
  `return class {\n${['appendSwitch', 'appendSwitches', 'async toggleWake', 'async readRounds', 'async toggleRounds'].map(method).join('\n')}\n};`)(
  wakeBand, wakeOutcome, roundsBand, roundsRefusal, document, fetch);
const pane = (session) => Object.assign(new Pane(), {
  sessionId: 'chat-1', session, wakeBusy: false, wakeNote: '', drawn: [], noteConnection() {},
  renderEditsBand() { this.bandEl = element(); this.appendSwitches(); this.drawn.push(this.bandEl.children.map((c) => c.textContent)); },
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
  assert.match(method('renderEditsBand'), /this\.appendSwitches\(\);/);
  assert.match(chatJs, /closest\('\.chat-wake-btn'\)\) this\.toggleWake\(\)/);
});

const roundsPane = () => Object.assign(pane({ status: 'active', wakeOnEvents: true }), { rounds: null, bandEl: element() });
const tail = (p) => p.drawn.at(-1).slice(2); // what stands after the self-start switch

test('the rounds switch shows only in a chat whose switch was set, with the words of the service', async () => {
  const p = roundsPane();
  answer = json(200, {});
  await p.readRounds();
  assert.deepEqual(tail(p), []);
  answer = json(200, { on: true, label: 'Rounds are resting: no new answer came in.' });
  await p.readRounds();
  assert.deepEqual(tail(p), ['Rounds are resting: no new answer came in.', 'Turn rounds off']);
  answer = () => { throw new Error('down'); };
  await p.readRounds();
  assert.equal(tail(p)[1], 'Turn rounds off'); // a failed read keeps what is shown
  p.sessionId = 'chat-2';
  p.renderEditsBand();
  assert.deepEqual(tail(p), []); // not those of the chat shown before
  assert.equal(roundsBand({ status: 'ended' }, { on: true, label: 'x' }).show, false);
});

test('a press on the rounds switch sends the flipped state once, then reads the state again', async () => {
  const p = roundsPane();
  p.rounds = { id: 'chat-1', on: true, label: 'a' };
  calls.length = 0;
  answer = () => (calls.at(-1)[1] === 'PATCH' ? json(200, { ok: true, autoRounds: false }) : json(200, { on: false, label: 'b' }))();
  await Promise.all([p.toggleRounds(), p.toggleRounds()]);
  assert.deepEqual(calls, [['api/chat/chat-1/auto-rounds', 'PATCH', '{"on":false}'], ['api/chat/chat-1/auto-rounds', undefined, undefined]]);
  assert.deepEqual(tail(p), ['b', 'Turn rounds on']);
  answer = () => (calls.at(-1)[1] === 'PATCH' ? json(404, { ok: false, error: 'Session not found' }) : json(200, { on: false, label: 'b' }))();
  await p.toggleRounds();
  assert.deepEqual(tail(p), ['b', 'Turn rounds on', 'Rounds not changed: Session not found']);
});

test('a read during a press changes nothing, and an older read may not answer after it', async () => {
  const p = roundsPane();
  p.rounds = { id: 'chat-1', on: true, label: 'old' };
  let late;
  answer = () => new Promise((done) => { late = () => done({ status: 200, json: async () => ({ on: true, label: 'stale' }) }); });
  const older = p.readRounds();
  let patched;
  answer = () => (calls.length && calls.at(-1)[1] === 'PATCH' ? new Promise((done) => { patched = () => done({ status: 200, json: async () => ({ ok: true }) }); }) : json(200, { on: false, label: 'new' })());
  const press = p.toggleRounds();
  calls.length = 0;
  await p.readRounds();
  assert.equal(calls.length, 0);
  assert.equal(p.rounds.busy, true);
  late();
  await older;
  assert.equal(p.rounds.label, 'old');
  calls.length = 0;
  patched();
  await press;
  assert.deepEqual(tail(p), ['new', 'Turn rounds on']);
});

test('the rounds button reaches toggleRounds, and a chat that is loaded or has replied reads its rounds', () => {
  assert.match(chatJs, /closest\('\.chat-rounds-btn'\)\) this\.toggleRounds\(\)/);
  assert.match(method('setSession'), /this\.readRounds\(\);/);
});
