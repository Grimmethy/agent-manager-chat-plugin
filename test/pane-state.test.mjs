// The full pane's profession border, header band and state effects (static/pane-state.js, chat looks FF-3): the pure decisions, and
// source-text checks of static/chat.js, static/multi-chat.js and static/chat.css, because no test loads the browser files.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { paneState, needKey, criticalOf, connectedFromStatus, statusFromError, CRITICAL_UNKNOWN_NOTE } from '../static/pane-state.js';
import { professionsFromResponse } from '../static/profession-view.js';

const read = (name) => readFileSync(fileURLToPath(new URL('../static/' + name, import.meta.url)), 'utf8');
const list = professionsFromResponse(200, { ok: true, professions: JSON.parse(read('professions.json')).professions });
const pending = (id) => [{ role: 'assistant', text: 'x', commandProposals: [{ proposalId: id, status: 'pending' }] }];
const chat = (extra) => ({ id: 'c1', profession: 'developer', transcript: [], ...extra });
const view = (extra) => paneState({ session: chat(), list, connected: true, seenNeed: '', busy: false, reducedMotion: false, ...extra });

test('a chat gets its profession colour and is ready', () => {
  const v = view();
  assert.deepEqual([v.colour, v.stateWord, v.classes, v.marker, v.note], ['#2F6FDE', 'ready', [], null, '']);
  assert.ok(v.textColour);
});

test('a profession with no colour, no profession and an unread list give no colour', () => {
  assert.equal(view({ session: chat({ profession: 'nobody' }) }).colour, null);
  assert.equal(view({ session: chat({ profession: undefined }) }).colour, null);
  assert.equal(view({ list: professionsFromResponse(500, null) }).colour, null);
  assert.equal(view({ list: null }).colour, null);
});

test('a waiting approval shakes until the chat has been looked at, and a new one shakes again', () => {
  const session = chat({ transcript: pending('p1') });
  const before = view({ session });
  assert.deepEqual([before.classes, before.stateWord], [['fx-shake'], 'needs you']);
  const after = view({ session, seenNeed: needKey(session) });
  assert.deepEqual([after.classes, after.stateWord], [[], 'needs you']);
  const next = chat({ transcript: pending('p2') });
  assert.deepEqual(view({ session: next, seenNeed: needKey(session) }).classes, ['fx-shake']);
});

test('needKey counts only undecided proposals and is empty otherwise', () => {
  assert.equal(needKey(null), '');
  assert.equal(needKey(chat()), '');
  assert.equal(needKey(chat({ transcript: [{ commandProposals: [{ proposalId: 'a', status: 'ran' }, { proposalId: 'b', status: 'denied' }] }] })), '');
  assert.equal(needKey(chat({ transcript: pending('p1') })), 'c1:p1');
});

test('with reduced motion, or a setting that cannot be read, a marker replaces the shake', () => {
  for (const reducedMotion of [true, null]) {
    const v = view({ session: chat({ transcript: pending('p1') }), reducedMotion });
    assert.deepEqual([v.classes, v.marker, v.stateWord], [['fx-needs-marker'], 'needs you', 'needs you']);
  }
});

test('a disconnected chat is grey with the word, keeps its colour value and does not shake', () => {
  const v = view({ session: chat({ transcript: pending('p1'), critical: true }), connected: false });
  assert.deepEqual([v.classes, v.stateWord, v.marker], [['fx-disconnected'], 'disconnected', 'disconnected']);
});

test('the critical slot: held is the orange border, transient the pulse, unreadable no border and a note', () => {
  assert.deepEqual(view({ session: chat({ critical: true }) }).classes, ['fx-critical']);
  assert.deepEqual(view({ session: chat({ critical: 'own' }) }).classes, ['fx-critical']);
  assert.deepEqual(view({ session: chat({ critical: 'transient' }) }).classes, ['fx-critical-pulse']);
  assert.deepEqual(view({ session: chat({ critical: 'other' }) }).classes, ['fx-critical-pulse']);
  const unknown = view({ session: chat({ critical: 'maybe' }) });
  assert.deepEqual([unknown.classes, unknown.note], [[], CRITICAL_UNKNOWN_NOTE]);
  for (const value of [undefined, null, false]) assert.deepEqual(criticalOf({ critical: value }), { critical: null, unknown: false });
});

test('a running reply reads working, unless something else is more important', () => {
  assert.equal(view({ busy: true }).stateWord, 'working');
  assert.equal(view({ busy: true, connected: false }).stateWord, 'disconnected');
  assert.equal(view({ busy: true, session: chat({ transcript: pending('p1') }) }).stateWord, 'needs you');
});

test('only no answer or a proxy that cannot reach the plugin counts as disconnected', () => {
  for (const s of [0, undefined, 502, 503, 504]) assert.equal(connectedFromStatus(s), false, String(s));
  for (const s of [200, 404, 409, 500]) assert.equal(connectedFromStatus(s), true, String(s));
  assert.equal(statusFromError(new Error('api/chat/x -> 502')), 502);
  assert.equal(statusFromError(new TypeError('Failed to fetch')), 0);
  assert.equal(statusFromError(new Error('api/chat/x -> timed out after 8s')), 0);
});

const chatJs = read('chat.js');
const css = read('chat.css');

test('chat.js draws the pane from paneState, marks it opened on touch and uses no timer for it', () => {
  assert.match(chatJs, /this\.root\.classList\.add\('chat-card'\)/);
  assert.match(chatJs, /this\.root\.addEventListener\('pointerdown', \(\) => this\.markOpened\(\)\)/);
  assert.match(chatJs, /applyEffects\(this\.root, view\)/);
  assert.match(chatJs, /watchReducedMotion\(window, /);
  assert.match(chatJs, /addEventListener\('offline'/);
  assert.doesNotMatch(read('pane-state.js'), /setInterval|setTimeout/);
});

test('the state word sits in the profession row under the header', () => {
  assert.match(chatJs, /<div class="chat-profession-row" hidden>[\s\S]*?chat-state-word[\s\S]*?<\/div>\n  <div class="chat-header-band" hidden>/);
});

test('picking a chat marks its pane opened', () => {
  const js = read('multi-chat.js');
  assert.match(js, /pickedId = id;\n      for \(const p of livePanes\) if \(p\.sessionId === id\) \{ pickedId = null; p\.markOpened\(\); \}/);
  assert.match(js, /id === pickedId\) \{ pickedId = null; pane\.markOpened\(\); \}/);
});

test('the chat the page shows by itself is not one the owner picked', () => {
  assert.match(read('multi-chat.js'), /if \(latest\) \{ selectChat\(latest\); pickedId = null; \}/);
});

test('the pane border takes the profession colour, grey without one, and the pulse fades only the border', () => {
  assert.match(css, /\.chat-card \{ border: 3px solid var\(--card-colour, #b4b4bc\); box-sizing: border-box; \}/);
  assert.match(css, /\.chat-card\.fx-critical-pulse \{ animation-name: chat-card-pulse; \}/);
  assert.match(css, /\.fx-disconnected \.chat-profession-row, \.fx-disconnected \.chat-header \{ filter: saturate/);
  const html = readFileSync(fileURLToPath(new URL('../templates/chat.html', import.meta.url)), 'utf8');
  assert.ok(html.indexOf('static/chat-effects.css') > html.indexOf('static/chat.css'), 'the effect borders win over the profession border');
});
