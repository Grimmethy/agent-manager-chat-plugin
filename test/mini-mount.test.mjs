import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { miniChatsFromRows, renderMiniMount } from '../static/mini-card.js';

// The mini row on the live chat screen (feature chat-layout FF-2): the pure helpers and the mount function; a fake document, no browser, no network.
const PALETTE = { professions: [{ id: 'developer', label: 'Developer', colour: '#2F6FDE' }] };
function fakeDoc() {
  const make = (tag) => ({ tag, children: [], attrs: {}, dataset: {}, style: { setProperty(k, v) { this[k] = v; } }, className: '', textContent: '',
    appendChild(c) { this.children.push(c); }, setAttribute(k, v) { this.attrs[k] = v; } });
  const doc = { createElement: make };
  return doc;
}
// A box whose textContent = '' clears its children, like the browser.
function box(doc) {
  const b = doc.createElement('div');
  let text = '';
  Object.defineProperty(b, 'textContent', { get: () => text, set: (v) => { text = v; if (v === '') b.children.length = 0; } });
  return b;
}
const ROWS = [
  { id: 'a', title: 'Alpha', profession: 'developer' },
  { id: 'b', title: 'Beta', profession: 'nobody' },
  { id: 'c', title: 'Gamma' },
];
const titles = (row) => row.children.map((t) => t.children[0].children[0].textContent);

test('miniChatsFromRows keeps rows with a text id, gives each the ready state, and answers [] for a list that is not an array', () => {
  const chats = miniChatsFromRows([{ id: 'a', title: 'A', profession: 'developer' }, { id: 7 }, null, { title: 'no id' }, { id: '' }]);
  assert.deepEqual(chats, [{ id: 'a', title: 'A', profession: 'developer', state: { needsOwner: false, opened: true, disconnected: false, critical: false } }]);
  for (const bad of [null, undefined, 'x', {}, 3]) assert.deepEqual(miniChatsFromRows(bad), []);
});

test('mount: one row with a tile for every chat, the active one included, in list order', () => {
  const doc = fakeDoc(); const b = box(doc);
  const r = renderMiniMount({ box: b, rows: ROWS, activeId: 'b', palette: PALETTE, reducedMotion: false, handlers: {}, doc });
  assert.equal(r.tiles, 3);
  assert.equal(b.children.length, 1);
  assert.equal(b.children[0].className, 'mini-row');
  assert.equal(b.children[0].children.length, 3);
  assert.deepEqual(titles(b.children[0]), ['Alpha', 'Beta', 'Gamma']);
});

test('mount: a tile takes its profession colour; an unknown or missing profession shows the name with no colour and the note', () => {
  const doc = fakeDoc(); const b = box(doc);
  renderMiniMount({ box: b, rows: ROWS, activeId: 'c', palette: PALETTE, reducedMotion: false, handlers: {}, doc });
  const [a, bb] = b.children[0].children;
  assert.equal(a.style['--card-colour'], '#2F6FDE');
  assert.equal(bb.style['--card-colour'], undefined);
  assert.match(bb.children[0].children[2].textContent, /next refresh/);
});

test('mount: a palette that could not be read still shows every tile, with the note', () => {
  const doc = fakeDoc(); const b = box(doc);
  renderMiniMount({ box: b, rows: ROWS, activeId: 'a', palette: null, reducedMotion: false, handlers: {}, doc });
  assert.deepEqual(titles(b.children[0]), ['Alpha', 'Beta', 'Gamma']);
  for (const tile of b.children[0].children) assert.match(tile.children[0].children[2].textContent, /next refresh/);
});

test('mount: tapping a tile makes that chat active; its close button closes it and never activates', () => {
  const doc = fakeDoc(); const b = box(doc); const calls = [];
  renderMiniMount({ box: b, rows: ROWS, activeId: 'a', palette: PALETTE, reducedMotion: false, handlers: { onActivate: (id) => calls.push('open ' + id), onClose: (id) => calls.push('close ' + id) }, doc });
  const beta = b.children[0].children[1];
  beta.children[0].onclick();
  beta.children[1].onclick();
  assert.deepEqual(calls, ['open b', 'close b']);
});

test('mount: a tile with a running turn shows Stop and End that call the handlers with its chat id; a tile without one shows neither', () => {
  const doc = fakeDoc(); const b = box(doc); const calls = [];
  const run = {
    view: (id) => ({ show: id === 'b', showStop: true, stopLabel: 'Stop', stopDisabled: false, note: 'Reply stopped' }),
    onStop: (id) => calls.push('stop ' + id),
    onEnd: (id) => calls.push('end ' + id),
  };
  renderMiniMount({ box: b, rows: ROWS, activeId: 'a', palette: PALETTE, reducedMotion: false, handlers: {}, run, doc });
  const [, beta, gamma] = b.children[0].children;
  assert.equal(gamma.children.length, 2, 'a tile whose chat is not running has no run controls');
  assert.equal(beta.children.length, 3, 'a running tile carries its run controls after the close button');
  assert.match(beta.className, /has-run/);
  const runBox = beta.children[2];
  assert.equal(runBox.className, 'mini-run');
  const [stop, end, note] = runBox.children;
  assert.equal(stop.className, 'mini-stop');
  assert.equal(stop.textContent, 'Stop');
  assert.equal(stop.attrs['aria-label'], 'Stop the reply in Beta');
  assert.equal(stop.attrs.disabled, undefined);
  assert.equal(end.className, 'mini-end');
  assert.equal(end.textContent, 'End');
  assert.equal(note.attrs.role, 'alert');
  assert.equal(note.textContent, 'Reply stopped');
  stop.onclick();
  end.onclick();
  assert.deepEqual(calls, ['stop b', 'end b']);
});

test('mount: a list that is not loaded yet draws nothing; a list that could not be read draws one line naming the reason and no tiles', () => {
  const doc = fakeDoc(); const b = box(doc);
  assert.deepEqual(renderMiniMount({ box: b, rows: null, activeId: 'a', palette: PALETTE, handlers: {}, doc }), { tiles: 0 });
  assert.equal(b.children.length, 0);
  const r = renderMiniMount({ box: b, rows: null, activeId: 'a', palette: PALETTE, error: 'The chat list could not be read (HTTP 500)', handlers: {}, doc });
  assert.equal(r.tiles, 0);
  assert.equal(b.children.length, 1);
  assert.equal(b.children[0].className, 'mini-error');
  assert.match(b.children[0].textContent, /HTTP 500/);
});

test('mount: a redraw replaces the old row, never adds a second one; a read failure removes the tiles even when the old rows are still known', () => {
  const doc = fakeDoc(); const b = box(doc);
  renderMiniMount({ box: b, rows: ROWS, activeId: 'a', palette: PALETTE, handlers: {}, doc });
  renderMiniMount({ box: b, rows: ROWS, activeId: 'b', palette: PALETTE, error: 'late note', handlers: {}, doc });
  assert.deepEqual(b.children.map((c) => c.className), ['mini-error']);
  assert.equal(b.children[0].textContent, 'late note');
  renderMiniMount({ box: b, rows: ROWS, activeId: 'b', palette: PALETTE, error: '', handlers: {}, doc });
  assert.deepEqual(b.children.map((c) => c.className), ['mini-row']);
  assert.deepEqual(titles(b.children[0]), ['Alpha', 'Beta', 'Gamma']);
});

test('mount: a single chat gives one tile for the active chat, which is not an error', () => {
  const doc = fakeDoc(); const b = box(doc);
  const r = renderMiniMount({ box: b, rows: [ROWS[0]], activeId: 'a', palette: PALETTE, handlers: {}, doc });
  assert.equal(r.tiles, 1);
  assert.equal(b.children[0].children.length, 1);
  assert.deepEqual(titles(b.children[0]), ['Alpha']);
});

test('the chat page links the mini-card and effects styles, the row is hidden (not removed) by the minis-hidden class, and the mount has no timer', () => {
  const html = fs.readFileSync(new URL('../templates/chat.html', import.meta.url), 'utf8');
  assert.match(html, /href="static\/mini-card\.css"/);
  assert.match(html, /href="static\/chat-effects\.css"/);
  assert.ok(html.indexOf('static/mini-card.css') > html.indexOf('static/chat.css'));
  assert.ok(html.indexOf('static/chat-effects.css') > html.indexOf('static/mini-card.css'), 'effects load after the card so they win over the profession colour');
  const css = fs.readFileSync(new URL('../static/chat.css', import.meta.url), 'utf8');
  assert.match(css, /\.minis-hidden \.mini-row, \.minis-hidden \.mini-tile \{ display: none; \}/);
  const multi = fs.readFileSync(new URL('../static/multi-chat.js', import.meta.url), 'utf8');
  const mountPart = multi.slice(multi.indexOf('const miniBox'), multi.indexOf('const miniBox') + 1400);
  assert.doesNotMatch(mountPart, /setInterval|setTimeout/);
  assert.match(multi, /root\.appendChild\(miniBox\)/);
  assert.ok(multi.indexOf('root.appendChild(host)') < multi.indexOf('root.appendChild(miniBox)'), 'the row is mounted under the chat host');
});

test('the boot wiring: tiles activate with selectChat and close with closeChat, the palette is stored, a failed list read sets the line, and every tab redraw redraws the row', () => {
  const multi = fs.readFileSync(new URL('../static/multi-chat.js', import.meta.url), 'utf8');
  assert.match(multi, /handlers: \{ onActivate: selectChat, onClose: closeChat \}/);
  assert.match(multi, /\.then\(\(p\) => \{ miniPalette = p; renderMini\(\); \}\)/);
  assert.match(multi, /\(e\) => \{ miniError = 'The chat list could not be read/);
  assert.match(multi, /\.then\(\(\) => \{ miniError = ''; renderTabs\(\); \}/);
  const tabs = multi.slice(multi.indexOf('function renderTabs()'), multi.indexOf('// --- toolbar: one "Layout" control'));
  assert.match(tabs, /renderMini\(\);\s*\}\s*$/);
});

test('mount: tiles drawn earlier are cleared when the list is no longer available, and only the line stays', () => {
  const doc = fakeDoc(); const b = box(doc);
  renderMiniMount({ box: b, rows: ROWS, activeId: 'a', palette: PALETTE, handlers: {}, doc });
  assert.equal(b.children.length, 1);
  renderMiniMount({ box: b, rows: null, activeId: 'a', palette: PALETTE, error: 'gone', handlers: {}, doc });
  assert.deepEqual(b.children.map((c) => c.className), ['mini-error']);
  renderMiniMount({ box: b, rows: null, activeId: 'a', palette: PALETTE, handlers: {}, doc });
  assert.equal(b.children.length, 0);
});

test('the row box never widens the page: it is capped to the page width and clips; the tiles scroll inside their own row', () => {
  const multi = fs.readFileSync(new URL('../static/multi-chat.js', import.meta.url), 'utf8');
  assert.match(multi, /\.multi-chat-minis \{[^}]*max-width:100%[^}]*overflow:hidden/);
  const css = fs.readFileSync(new URL('../static/mini-card.css', import.meta.url), 'utf8');
  assert.match(css, /\.mini-row \{[^}]*overflow-x: auto/);
});
