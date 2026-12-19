// The mini card and the swipe between chats (design: docs/mini-card.md), as pure functions plus a small DOM builder.
// One active chat full width, the other chats as a single row of small tiles under it. Everything works by tap or swipe: no hover.
// No timers and no polling: the caller redraws when a chat changes, and the swipe listens to touch events.
// Tested with `node --test` (test/mini-card.test.mjs).
import { effectsFor } from './chat-effects.js';
import { textColourOn, isHex } from './profession-palette.js';

// Starting values for the owner to tune with the preview; none is measured from real use yet.
// A swipe must travel at least this many px sideways (about an eighth of a 375 px screen, a short thumb flick).
export const SWIPE_MIN_DISTANCE = 48;
// ...and must be mostly sideways: the up/down travel may be at most this share of the sideways travel (a scroll is not a swipe).
export const SWIPE_MAX_VERTICAL_RATIO = 0.6;
// The smallest touch target of a tile, in px (the common 44 px guidance for fingers); the CSS repeats it.
export const MIN_TOUCH_TARGET = 44;

const NOTE_NO_COLOUR = 'Profession colour not available; it will be drawn on the next refresh.';

function professionIndex(palette) {
  const out = new Map();
  const list = palette && Array.isArray(palette.professions) ? palette.professions : [];
  for (const p of list) if (p && typeof p.id === 'string') out.set(p.id, p);
  return out;
}

// What one card shows. chat: { id, title, profession, state: { needsOwner, opened, disconnected, critical } }.
// An unknown profession (or a palette that could not be read) keeps the chat name, has no colour and carries a note.
export function cardModel(chat, palette, reducedMotion) {
  const c = chat || {};
  const title = typeof c.title === 'string' && c.title.trim() ? c.title : String(c.id || 'Chat');
  const profession = professionIndex(palette).get(c.profession);
  const hasColour = !!profession && isHex(profession.colour);
  const effects = effectsFor(c.state || {}, reducedMotion);
  const stateWord = effects.word || effects.marker || ((c.state || {}).needsOwner && !(c.state || {}).opened ? 'needs you' : 'ready');
  const label = profession && typeof profession.label === 'string' && profession.label.trim() ? profession.label : '';
  return {
    id: c.id,
    title,
    professionLabel: label,
    colour: hasColour ? profession.colour : null,
    textColour: hasColour ? textColourOn(profession.colour) : null,
    stateWord,
    classes: effects.classes,
    marker: effects.marker,
    note: hasColour ? '' : NOTE_NO_COLOUR,
    ariaLabel: title + (label ? ', ' + label : '') + ', ' + stateWord,
  };
}

// 'left', 'right' or null for a touch that went from start to end ({x, y} in px).
export function swipeDirection(start, end) {
  if (!start || !end) return null;
  const dx = end.x - start.x;
  const dy = end.y - start.y;
  if (Math.abs(dx) < SWIPE_MIN_DISTANCE) return null;
  if (Math.abs(dy) > SWIPE_MAX_VERTICAL_RATIO * Math.abs(dx)) return null;
  return dx < 0 ? 'left' : 'right';
}

// The chat to make active after a swipe. Swiping left brings the next chat in, swiping right the previous one; at either end it stays.
export function nextActive(ids, activeId, direction) {
  const list = Array.isArray(ids) ? ids : [];
  const i = list.indexOf(activeId);
  if (i < 0) return list.length ? list[0] : null;
  if (direction === 'left') return list[Math.min(i + 1, list.length - 1)];
  if (direction === 'right') return list[Math.max(i - 1, 0)];
  return activeId;
}

// The whole screen model: the active card, and the minis (every other chat, in order) for the one row under it.
export function rowModel(chats, activeId, palette, reducedMotion) {
  const list = Array.isArray(chats) ? chats : [];
  const active = list.find((c) => c && c.id === activeId) || list[0] || null;
  return {
    active: active ? cardModel(active, palette, reducedMotion) : null,
    minis: list.filter((c) => c && active && c.id !== active.id).map((c) => cardModel(c, palette, reducedMotion)),
  };
}

// The chats the mini row is built from, out of the session list rows (GET api/chat/sessions). A row without a text id is skipped; a list that
// is not an array gives no chats. The row carries no state flags yet, so every chat is 'ready' (opened, nothing waiting, not disconnected).
export function miniChatsFromRows(rows) {
  if (!Array.isArray(rows)) return [];
  return rows
    .filter((r) => r && typeof r.id === 'string' && r.id !== '')
    .map((r) => ({ id: r.id, title: r.title, profession: r.profession, state: { needsOwner: false, opened: true, disconnected: false, critical: false } }));
}

function el(doc, tag, className, text) {
  const e = doc.createElement(tag);
  if (className) e.className = className;
  if (text !== undefined) e.textContent = text;
  return e;
}

// Stop and End for a tile whose chat has a running turn, or whose stop failed (the view comes from static/stop-view.js).
function miniRunControls(card, handlers, doc, wrap) {
  wrap.className += ' has-run';
  const box = el(doc, 'div', 'mini-run');
  const button = (cls, text, label, onClick) => {
    const btn = el(doc, 'button', cls, text);
    btn.setAttribute('type', 'button');
    btn.setAttribute('aria-label', label + ' ' + card.title);
    btn.onclick = () => { if (onClick) onClick(card.id); };
    box.appendChild(btn);
    return btn;
  };
  if (card.run.showStop) {
    const stop = button('mini-stop', card.run.stopLabel, 'Stop the reply in', handlers.onStop);
    if (card.run.stopDisabled) stop.setAttribute('disabled', 'disabled');
  }
  button('mini-end', 'End', 'End', handlers.onEnd);
  if (card.run.note) {
    const note = el(doc, 'span', 'mini-run-note', card.run.note);
    note.setAttribute('role', 'alert');
    box.appendChild(note);
  }
  return box;
}

// One mini tile: a button that makes the chat active (tap), and a separate close button beside it (not nested, so a close never also activates).
export function renderMiniTile(card, handlers, doc) {
  const h = handlers || {};
  const wrap = el(doc, 'div', 'mini-tile ' + card.classes.join(' '));
  wrap.dataset.chat = String(card.id);
  if (card.colour) wrap.style.setProperty('--card-colour', card.colour);
  const main = el(doc, 'button', 'mini-card');
  main.setAttribute('type', 'button');
  main.setAttribute('aria-label', card.ariaLabel);
  main.appendChild(el(doc, 'span', 'mini-title', card.title));
  main.appendChild(el(doc, 'span', 'mini-state', card.stateWord));
  if (card.note) main.appendChild(el(doc, 'span', 'mini-note', card.note));
  main.onclick = () => { if (h.onActivate) h.onActivate(card.id); };
  wrap.appendChild(main);
  const close = el(doc, 'button', 'mini-close', '×');
  close.setAttribute('type', 'button');
  close.setAttribute('aria-label', 'Close ' + card.title);
  close.onclick = () => { if (h.onClose) h.onClose(card.id); };
  wrap.appendChild(close);
  if (card.run && card.run.show) wrap.appendChild(miniRunControls(card, h, doc, wrap));
  return wrap;
}

// The single row of small tiles. An empty list gives an empty row (nothing to draw is not an error).
export function renderMiniRow(root, minis, handlers, doc) {
  const d = doc || root.ownerDocument;
  root.textContent = '';
  const row = el(d, 'div', 'mini-row');
  row.setAttribute('role', 'list');
  for (const card of minis) row.appendChild(renderMiniTile(card, handlers, d));
  root.appendChild(row);
  return row;
}

// Fills the mini row box for the live chat screen: the tiles for every chat except the active one, and one line naming the reason when the chat list
// could not be read. Redrawn by the caller when a chat or the list changes (an event), never on a timer. rows = null means the list is not loaded yet.
export function renderMiniMount({ box, rows, activeId, palette, reducedMotion, error, handlers, run, doc }) {
  const d = doc || box.ownerDocument;
  box.textContent = '';
  let tiles = 0;
  if (!error && Array.isArray(rows)) {   // a list that could not be read draws no tiles, only the line
    const model = rowModel(miniChatsFromRows(rows), activeId, palette, reducedMotion);
    if (run) for (const card of model.minis) card.run = run.view(card.id);
    renderMiniRow(box, model.minis, run ? { ...handlers, onStop: run.onStop, onEnd: run.onEnd } : handlers, d);
    tiles = model.minis.length;
  }
  if (error) box.appendChild(el(d, 'p', 'mini-error', String(error)));
  return { tiles };
}

// Listens for a swipe on an element with touch events (no timer, no polling). onSwipe('left'|'right'). Returns a function that stops listening.
export function attachSwipe(target, onSwipe) {
  let start = null;
  const point = (ev) => {
    const t = (ev.changedTouches && ev.changedTouches[0]) || (ev.touches && ev.touches[0]);
    return t ? { x: t.clientX, y: t.clientY } : null;
  };
  const down = (ev) => { start = point(ev); };
  const up = (ev) => {
    const dir = swipeDirection(start, point(ev));
    start = null;
    if (dir) onSwipe(dir);
  };
  const cancel = () => { start = null; };
  target.addEventListener('touchstart', down);
  target.addEventListener('touchend', up);
  target.addEventListener('touchcancel', cancel);
  return () => {
    target.removeEventListener('touchstart', down);
    target.removeEventListener('touchend', up);
    target.removeEventListener('touchcancel', cancel);
  };
}
