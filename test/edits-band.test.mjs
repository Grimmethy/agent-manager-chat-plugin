// The Edits band in the pane header (chat toggles FF-1): source-text checks of static/chat.js and static/chat.css, because no test loads the
// browser file. The wording itself is tested in test/edits-view.test.mjs.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const read = (name) => readFileSync(fileURLToPath(new URL('../static/' + name, import.meta.url)), 'utf8');
const chatJs = read('chat.js');
const chatCss = read('chat.css');
const palette = JSON.parse(read('professions.json'));

// The text of one method of the ChatPane class: from its signature to the next two-space-indented method.
function methodBody(name) {
  const start = chatJs.indexOf('  ' + name + '(');
  assert.ok(start > 0, name + ' exists');
  const next = chatJs.indexOf('\n  }\n', start);
  return chatJs.slice(start, next);
}

test('the pane markup has one header band row between the header and the context log panel', () => {
  assert.match(chatJs, /<\/div>\n  <div class="chat-header-band" hidden><\/div>\n  <div class="chat-context-log-panel" hidden>/);
  assert.match(chatJs, /this\.bandEl = q\('\.chat-header-band'\)/);
});

test('chat.js imports the Edits wording from edits-view.js', () => {
  assert.match(chatJs, /import \{ editsFromResponse, editsBand, editsPatchBody, editsToggleOutcome \} from "\.\/edits-view\.js";/);
});

test('loadEdits reads GET api/chat/<id>/edits for the chat on screen and ignores an answer that arrives after another chat was opened', () => {
  const body = methodBody('async loadEdits');
  assert.match(body, /fetch\(`api\/chat\/\$\{encodeURIComponent\(id\)\}\/edits`\)/);
  assert.doesNotMatch(body, /method:/, 'reading changes nothing');
  assert.match(body, /if \(this\.sessionId !== id\) return;/);
  assert.match(body, /editsFromResponse\(status, body\)/);
});

test('toggleEdits sends PATCH api/chat/<id>/edits with the flipped state, once at a time, and words the answer with editsToggleOutcome', () => {
  const body = methodBody('async toggleEdits');
  assert.match(body, /fetch\(`api\/chat\/\$\{encodeURIComponent\(id\)\}\/edits`, \{/);
  assert.match(body, /method: 'PATCH'/);
  assert.match(body, /JSON\.stringify\(editsPatchBody\(this\.editsView\)\)/);
  assert.match(body, /this\.editsBusy\) return;/);
  assert.match(body, /editsToggleOutcome\(status, body\)/);
  assert.match(body, /if \(out\.ok\) \{ this\.editsView = out\.view; this\.editsNote = ''; \} else \{ this\.editsNote = out\.note; \}/, 'a refusal keeps the old state and shows the reason');
  assert.doesNotMatch(body, /DELETE|removeItem|unlink/);
});

test('render asks for the Edits state once per chat shown, never on a timer', () => {
  const body = methodBody('render');
  assert.match(body, /this\.editsFor !== this\.sessionId/);
  assert.match(body, /this\.loadEdits\(\)/);
  assert.doesNotMatch(chatJs.slice(chatJs.indexOf('async loadEdits'), chatJs.indexOf('renderEditsBand() {')), /setInterval|setTimeout/);
});

test('renderEditsBand draws the label, the toggle button and the note, and hides the band when there is nothing to say', () => {
  const body = methodBody('renderEditsBand');
  assert.match(body, /this\.bandEl\.hidden = !band\.show/);
  assert.match(body, /'chat-edits-label' \+ \(band\.mark \? ' chat-edits-red' : ''\)/);
  assert.match(body, /btn\.className = 'secondary chat-edits-btn'/);
  assert.match(body, /btn\.disabled = band\.buttonDisabled/);
  assert.match(body, /note\.className = 'chat-edits-note'/);
  assert.doesNotMatch(body, /innerHTML/, 'the server words go in as text');
});

test('the band click opens the toggle only from the button', () => {
  assert.match(chatJs, /this\.bandEl\.onclick = \(ev\) => \{ if \(ev\.target && ev\.target\.closest && ev\.target\.closest\('\.chat-edits-btn'\)\) this\.toggleEdits\(\); \};/);
});

function rule(selector) {
  const esc = selector.replace(/[.[\]]/g, '\\$&');
  const m = chatCss.match(new RegExp('(?:^|\\n)' + esc + ' \\{([^}]*)\\}'));
  assert.ok(m, 'chat.css has a rule for ' + selector);
  return m[1];
}

test('the band is a wrapping flex row, hidden by the hidden attribute', () => {
  const r = rule('.chat-header-band');
  assert.match(r, /display: flex/);
  assert.match(r, /flex-wrap: wrap/);
  assert.match(rule('.chat-header-band[hidden]'), /display: none/);
});

test('the mark is the red of professions.json edits-on, on the label and on its dot', () => {
  const red = palette.reserved.find((s) => s.id === 'edits-on').colour;
  assert.match(rule('.chat-edits-red'), new RegExp('color: ' + red, 'i'));
  assert.match(rule('.chat-edits-red::before'), new RegExp('background: ' + red, 'i'));
});

test('the toggle button is at least 44 px tall and the note takes its own full row', () => {
  assert.match(rule('.chat-edits-btn'), /min-height: 44px/);
  assert.match(rule('.chat-edits-note'), /flex: 1 1 100%/);
});
