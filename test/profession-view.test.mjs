// The profession selector in the pane header band: the pure helpers, and source-text checks of static/chat.js and static/chat.css
// (no test loads the browser file).
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { professionsFromResponse, professionBand, professionOutcome } from '../static/profession-view.js';

const read = (name) => readFileSync(fileURLToPath(new URL('../static/' + name, import.meta.url)), 'utf8');
const chatJs = read('chat.js');
const chatCss = read('chat.css');
const LIST = { items: [{ id: 'developer', label: 'Developer', colour: '#2F6FDE' }, { id: 'conversational', label: 'Conversational', colour: '#FFFFFF' }], warning: '' };

test('the list keeps usable rows and the server warning; a failed read says why', () => {
  const ok = professionsFromResponse(200, { ok: true, professions: [LIST.items[0], { id: 7 }, null], warning: 'old list' });
  assert.deepEqual(ok, { items: [LIST.items[0]], warning: 'old list' });
  assert.deepEqual(professionsFromResponse(500, null), { items: [], warning: 'The profession list was not read: HTTP 500' });
  assert.match(professionsFromResponse(0, null).warning, /no answer/);
});

test('the row shows the chat profession with its colour and marks it in the list', () => {
  const v = professionBand(LIST, { profession: 'developer' }, false, '');
  assert.equal(v.label, 'Developer');
  assert.equal(v.colour, '#2F6FDE');
  assert.deepEqual(v.items.map((i) => i.selected), [true, false]);
  assert.equal(v.disabled, false);
});

test('a chat with no profession says so, with no colour and nothing marked', () => {
  const v = professionBand(LIST, {}, false, '');
  assert.match(v.label, /not set/);
  assert.equal(v.colour, null);
  assert.ok(v.items.every((i) => !i.selected));
});

test('the row is hidden until list and chat are known, disabled while saving or when the list is empty, and joins the notes', () => {
  assert.equal(professionBand(null, {}, false, '').show, false);
  assert.equal(professionBand(LIST, null, false, '').show, false);
  assert.equal(professionBand(LIST, {}, true, '').disabled, true);
  assert.equal(professionBand({ items: [], warning: 'w' }, {}, false, 'n').disabled, true);
  assert.equal(professionBand({ items: [], warning: 'w' }, {}, false, 'n').note, 'w n');
});

test('only a 200 with ok and a session is a change; a refusal says why', () => {
  assert.deepEqual(professionOutcome(200, { ok: true, session: { id: 'a' } }), { ok: true, session: { id: 'a' }, note: '' });
  assert.deepEqual(professionOutcome(409, { ok: false, error: 'busy' }), { ok: false, session: null, note: 'Profession not changed: busy' });
  assert.equal(professionOutcome(200, { ok: true }).ok, false);
  assert.equal(professionOutcome(200, { ok: false, session: { id: 'a' } }).ok, false);
});

function methodBody(name) {
  const start = chatJs.indexOf('  ' + name + '(');
  assert.ok(start > 0, name + ' exists');
  return chatJs.slice(start, chatJs.indexOf('\n  }\n', start));
}

test('the pane has the selector row in the header band, above the Edits row', () => {
  assert.match(chatJs, /<div class="chat-profession-row" hidden>[\s\S]*?chat-profession-btn[\s\S]*?<\/div>\n  <div class="chat-header-band" hidden>/);
});

test('the selector reads the list, sends the PATCH, refuses a change while a reply streams and redraws with the new chat', () => {
  assert.match(methodBody('async loadProfessions'), /fetch\('api\/chat\/professions'\)/);
  const body = methodBody('async chooseProfession');
  assert.match(body, /fetch\(`api\/chat\/\$\{encodeURIComponent\(id\)\}\/profession`, \{/);
  assert.match(body, /method: 'PATCH'/);
  assert.match(body, /if \(this\.isSending\) \{/);
  assert.match(body, /if \(out\.ok\) \{ this\.setSession\(out\.session\); this\.render\(\); \}/);
  assert.match(methodBody('render'), /this\.renderProfessionRow\(\);/);
  assert.doesNotMatch(methodBody('renderProfessionRow'), /innerHTML/, 'labels go in as text');
});

test('the dropdown is full width with 44 px targets and scrolls inside itself', () => {
  assert.match(chatCss, /\.chat-profession-btn, \.chat-profession-option \{[^}]*width: 100%; min-height: 44px/);
  assert.match(chatCss, /\.chat-profession-menu \{[^}]*max-height: 45vh; overflow-y: auto/);
});
