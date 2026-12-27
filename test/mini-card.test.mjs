import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import {
  SWIPE_MIN_DISTANCE, SWIPE_MAX_VERTICAL_RATIO, MIN_TOUCH_TARGET,
  cardModel, swipeDirection, nextActive, rowModel, renderMiniTile, renderMiniRow, renderMiniMount, attachSwipe,
} from '../static/mini-card.js';

const read = (rel) => readFileSync(fileURLToPath(new URL(rel, import.meta.url)), 'utf8');
const PALETTE = JSON.parse(read('../static/professions.json'));
const CSS = read('../static/mini-card.css');
const JS = read('../static/mini-card.js');
const PREVIEW_JS = read('../static/mini-card-preview.js');
const PREVIEW_HTML = read('../static/mini-card-preview.html');

const chat = (over) => ({ id: 'c1', title: 'Build review', profession: 'developer', state: {}, ...over });

test('a card takes its colour, label and text colour from the palette for every profession', () => {
  for (const p of PALETTE.professions) {
    const m = cardModel(chat({ profession: p.id }), PALETTE, false);
    assert.equal(m.colour, p.colour, p.id);
    assert.equal(m.professionLabel, p.label);
    assert.ok(m.textColour === '#000000' || m.textColour === '#FFFFFF');
    assert.equal(m.note, '');
  }
});

test('an unknown profession or an unreadable palette keeps the chat name, has no colour and carries a note', () => {
  for (const [c, pal] of [[chat({ profession: 'nobody' }), PALETTE], [chat(), null], [chat({ profession: undefined }), PALETTE]]) {
    const m = cardModel(c, pal, false);
    assert.equal(m.title, 'Build review');
    assert.equal(m.colour, null);
    assert.match(m.note, /next refresh/);
  }
});

test('a missing title falls back to the id and a missing chat does not throw', () => {
  assert.equal(cardModel(chat({ title: '  ' }), PALETTE, false).title, 'c1');
  assert.equal(cardModel(null, PALETTE, false).title, 'Chat');
});

test('the state word follows the effects: ready, needs you, critical, disconnected', () => {
  assert.equal(cardModel(chat(), PALETTE, false).stateWord, 'ready');
  assert.equal(cardModel(chat({ state: { needsOwner: true, opened: false } }), PALETTE, false).stateWord, 'needs you');
  assert.equal(cardModel(chat({ state: { needsOwner: true, opened: true } }), PALETTE, false).stateWord, 'ready');
  assert.equal(cardModel(chat({ state: { critical: 'other' } }), PALETTE, true).stateWord, 'critical');
  assert.equal(cardModel(chat({ state: { disconnected: true } }), PALETTE, false).stateWord, 'disconnected');
});

test('the card carries the effect classes: shake with motion, static marker without, nothing for a calm chat', () => {
  assert.deepEqual(cardModel(chat({ state: { needsOwner: true } }), PALETTE, false).classes, ['fx-shake']);
  assert.deepEqual(cardModel(chat({ state: { needsOwner: true } }), PALETTE, null).classes, ['fx-needs-marker']);
  assert.deepEqual(cardModel(chat(), PALETTE, false).classes, []);
  assert.deepEqual(cardModel(chat({ state: { disconnected: true } }), PALETTE, false).classes, ['fx-disconnected']);
});

test('the aria label names the chat, the profession and the state', () => {
  assert.equal(cardModel(chat(), PALETTE, false).ariaLabel, 'Build review, Developer, ready');
  assert.equal(cardModel(chat({ profession: 'x' }), PALETTE, false).ariaLabel, 'Build review, ready');
});

test('swipeDirection: a long mostly-sideways move is a swipe, a short or steep one is not', () => {
  const d = SWIPE_MIN_DISTANCE;
  assert.equal(swipeDirection({ x: 200, y: 100 }, { x: 200 - d, y: 100 }), 'left');
  assert.equal(swipeDirection({ x: 100, y: 100 }, { x: 100 + d, y: 100 }), 'right');
  assert.equal(swipeDirection({ x: 200, y: 100 }, { x: 200 - d + 1, y: 100 }), null);
  const dx = 100;
  assert.equal(swipeDirection({ x: 0, y: 0 }, { x: dx, y: SWIPE_MAX_VERTICAL_RATIO * dx }), 'right');
  assert.equal(swipeDirection({ x: 0, y: 0 }, { x: dx, y: SWIPE_MAX_VERTICAL_RATIO * dx + 1 }), null);
  assert.equal(swipeDirection(null, { x: 1, y: 1 }), null);
});

test('nextActive: left goes forward, right goes back, both stop at the ends, unknown goes to the first', () => {
  const ids = ['a', 'b', 'c'];
  assert.equal(nextActive(ids, 'a', 'left'), 'b');
  assert.equal(nextActive(ids, 'b', 'right'), 'a');
  assert.equal(nextActive(ids, 'c', 'left'), 'c');
  assert.equal(nextActive(ids, 'a', 'right'), 'a');
  assert.equal(nextActive(ids, 'b', null), 'b');
  assert.equal(nextActive(ids, 'zzz', 'left'), 'a');
  assert.equal(nextActive([], 'a', 'left'), null);
});

test('rowModel: one active card, every other chat as a mini in order, a missing active id falls back to the first chat', () => {
  const chats = [chat({ id: 'a' }), chat({ id: 'b' }), chat({ id: 'c' })];
  const m = rowModel(chats, 'b', PALETTE, false);
  assert.equal(m.active.id, 'b');
  assert.deepEqual(m.minis.map((x) => x.id), ['a', 'c']);
  assert.equal(rowModel(chats, 'nope', PALETTE, false).active.id, 'a');
  assert.deepEqual(rowModel([], 'a', PALETTE, false), { active: null, minis: [] });
});

// A tiny stand-in for the document and its elements.
function fakeDoc() {
  const make = (tag) => ({ tag, children: [], attrs: {}, dataset: {}, style: { setProperty(k, v) { this[k] = v; } }, className: '', textContent: '',
    appendChild(c) { this.children.push(c); }, setAttribute(k, v) { this.attrs[k] = v; } });
  return { createElement: make };
}

test('a tile: tap activates the chat, the close button closes it and never activates', () => {
  const calls = [];
  const card = cardModel(chat(), PALETTE, false);
  const tile = renderMiniTile(card, { onActivate: (id) => calls.push('open ' + id), onClose: (id) => calls.push('close ' + id) }, fakeDoc());
  const [main, close] = tile.children;
  assert.equal(tile.style['--card-colour'], '#2F6FDE');
  assert.equal(main.attrs.type, 'button');
  assert.equal(main.attrs['aria-label'], 'Build review, Developer, ready');
  assert.deepEqual(main.children.map((c) => c.textContent), ['Build review', 'ready']);
  main.onclick();
  close.onclick();
  assert.deepEqual(calls, ['open c1', 'close c1']);
  assert.equal(close.attrs['aria-label'], 'Close Build review');
  assert.ok(!main.children.includes(close), 'close is a sibling, not inside the tap target');
});

test('a tile with no colour sets no colour property and shows its note', () => {
  const tile = renderMiniTile(cardModel(chat({ profession: 'x' }), PALETTE, false), {}, fakeDoc());
  assert.equal(tile.style['--card-colour'], undefined);
  assert.match(tile.children[0].children[2].textContent, /next refresh/);
  tile.children[0].onclick();
  tile.children[1].onclick();
});

test('renderMiniRow draws one row with one tile per mini, and an empty list draws an empty row', () => {
  const doc = fakeDoc();
  const root = doc.createElement('div');
  const minis = rowModel([chat({ id: 'a' }), chat({ id: 'b' }), chat({ id: 'c' })], 'a', PALETTE, false).minis;
  const row = renderMiniRow(root, minis, {}, doc);
  assert.equal(root.children.length, 1);
  assert.equal(row.attrs.role, 'list');
  assert.equal(row.children.length, 2);
  assert.equal(renderMiniRow(doc.createElement('div'), [], {}, doc).children.length, 0);
});

test('attachSwipe reports a swipe from the touch events, ignores a short one and a cancelled one, and detaches', () => {
  const handlers = {};
  const target = { addEventListener: (t, h) => { handlers[t] = h; }, removeEventListener: (t) => { delete handlers[t]; } };
  const seen = [];
  const detach = attachSwipe(target, (d) => seen.push(d));
  const touch = (x, y) => ({ changedTouches: [{ clientX: x, clientY: y }] });
  handlers.touchstart(touch(200, 50)); handlers.touchend(touch(100, 55));
  handlers.touchstart(touch(100, 50)); handlers.touchend(touch(200, 50));
  handlers.touchstart(touch(100, 50)); handlers.touchend(touch(110, 50));
  handlers.touchstart(touch(300, 50)); handlers.touchcancel(); handlers.touchend(touch(100, 50));
  assert.deepEqual(seen, ['left', 'right']);
  detach();
  assert.deepEqual(Object.keys(handlers), []);
});

test('the tile is at least the touch target high and the CSS repeats the constants', () => {
  const h = Number(CSS.match(/--mini-tile-height:\s*(\d+)px/)[1]);
  assert.ok(h >= MIN_TOUCH_TARGET);
  assert.match(CSS, /\.mini-card \{[^}]*min-height: 44px/);
  assert.equal(MIN_TOUCH_TARGET, 44);
});

test('one row that scrolls inside itself, never widens the page, and nothing depends on hover', () => {
  assert.match(CSS, /\.mini-row \{[^}]*flex-wrap: nowrap[^}]*overflow-x: auto/);
  assert.ok(!CSS.includes(':hover'));
  assert.match(CSS, /\.mini-tile \{[^}]*border: var\(--mini-border-width\) solid var\(--card-colour/);
  assert.match(CSS, /\.mini-close::after \{[^}]*width: 44px; height: 44px/);
});

test('a tile keeps its set width however long its title is (a flex item will not shrink below its text unless min-width is 0)', () => {
  // Seen live at 375 px (2026-12-18): 545 tiles with long nowrap titles each measured about 1290 px wide, not 112 px, and the row was 690,000 px wide.
  const rule = CSS.match(/\.mini-tile \{[^}]*\}/)[0];
  assert.match(rule, /flex: 0 0 var\(--mini-tile-width\)/);
  assert.match(rule, /min-width: 0/);
  assert.match(CSS, /--mini-tile-width:\s*112px/);
});

test('the modules use no timer and no polling', () => {
  for (const text of [JS, PREVIEW_JS]) for (const banned of ['setInterval', 'setTimeout', 'requestAnimationFrame']) assert.ok(!text.includes(banned), banned);
});

test('the preview page is phone-ready, relative, loads effects after the card CSS, and lists every profession and every state', () => {
  assert.match(PREVIEW_HTML, /name="viewport"/);
  assert.ok(PREVIEW_HTML.indexOf('mini-card.css') < PREVIEW_HTML.indexOf('chat-effects.css'));
  assert.match(PREVIEW_HTML, /id="by-profession"/);
  assert.match(PREVIEW_HTML, /id="by-state"/);
  assert.match(PREVIEW_JS, /fetch\('professions\.json'\)/);
  for (const word of ['needs you', 'critical, this chat', 'critical, another chat holds it', 'disconnected', 'ready']) assert.ok(PREVIEW_JS.includes(word), word);
  assert.match(PREVIEW_JS, /could not be read/);
});

test('renderMiniMount draws one tile per row, and the row without a profession gets no colour', () => {
  const doc = fakeDoc();
  const box = doc.createElement('div');
  const rows = [{ id: 'a', title: 'A', profession: 'developer' }, { id: 'b', title: 'B', profession: null }];
  const { tiles } = renderMiniMount({ box, rows, activeId: null, palette: PALETTE, reducedMotion: false, error: null, handlers: {}, doc });
  assert.equal(tiles, 2);
  const row = box.children[0];
  assert.equal(row.children.length, 2);
  assert.equal(row.children[0].style['--card-colour'], '#2F6FDE');
  assert.equal(row.children[1].style['--card-colour'], undefined);
});

test('renderMiniMount keeps the active chat tile: tile count equals row count', () => {
  const doc = fakeDoc();
  const box = doc.createElement('div');
  const rows = [{ id: 'a', title: 'A', profession: 'developer' }, { id: 'b', title: 'B', profession: 'developer' }, { id: 'c', title: 'C', profession: 'developer' }];
  const { tiles } = renderMiniMount({ box, rows, activeId: 'b', palette: PALETTE, reducedMotion: false, error: null, handlers: {}, doc });
  assert.equal(tiles, 3);
  const row = box.children[0];
  assert.equal(row.children.length, 3);
  assert.equal(row.children[1].dataset.chat, 'b');
});

test('renderMiniMount with an error draws one reason line and no tiles', () => {
  const doc = fakeDoc();
  const box = doc.createElement('div');
  const rows = [{ id: 'a', title: 'A', profession: 'developer' }];
  const { tiles } = renderMiniMount({ box, rows, activeId: 'a', palette: PALETTE, reducedMotion: false, error: 'list failed', handlers: {}, doc });
  assert.equal(tiles, 0);
  assert.equal(box.children.length, 1);
  assert.equal(box.children[0].tag, 'p');
  assert.equal(box.children[0].className, 'mini-error');
  assert.equal(box.children[0].textContent, 'list failed');
});

test('a profession whose colour in the palette is not a valid colour gets no colour and the note', () => {
  const broken = { professions: [{ id: 'developer', label: 'Developer', colour: 'blue-ish' }] };
  const m = cardModel(chat(), broken, false);
  assert.equal(m.colour, null);
  assert.equal(m.textColour, null);
  assert.match(m.note, /next refresh/);
});
