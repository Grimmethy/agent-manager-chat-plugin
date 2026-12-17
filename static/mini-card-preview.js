// Page script for mini-card-preview.html: reads professions.json once and draws example cards for every profession and every state.
// No timers: it draws on load, and again only when a tap or swipe changes the active chat.
import { cardModel, rowModel, renderMiniRow, renderMiniTile, attachSwipe, nextActive } from './mini-card.js';
import { watchReducedMotion, applyEffects, effectsFor } from './chat-effects.js';

const status = document.getElementById('status');
let reduced = null;

const STATES = [
  ['ready', {}],
  ['needs you (not opened)', { needsOwner: true, opened: false }],
  ['critical, this chat', { critical: 'own' }],
  ['critical, another chat holds it', { critical: 'other' }],
  ['disconnected', { disconnected: true }],
];

function note(text) {
  status.textContent = text;
}

function drawList(root, palette, chats) {
  root.textContent = '';
  for (const chat of chats) {
    const card = cardModel(chat, palette, reduced);
    const tile = renderMiniTile(card, {}, document);
    root.appendChild(tile);
    applyEffects(tile, effectsFor(chat.state || {}, reduced));
  }
}

function draw(palette, activeId, chats) {
  const model = rowModel(chats, activeId, palette, reduced);
  const area = document.getElementById('swipe-area');
  area.textContent = '';
  if (model.active) {
    const a = document.createElement('div');
    a.className = 'active-card';
    if (model.active.colour) a.style.setProperty('--card-colour', model.active.colour);
    const name = document.createElement('strong');
    name.textContent = model.active.title;
    const word = document.createElement('span');
    word.textContent = model.active.stateWord + (model.active.note ? ' - ' + model.active.note : '');
    a.appendChild(name);
    a.appendChild(word);
    area.appendChild(a);
  }
  renderMiniRow(document.getElementById('demo-row'), model.minis, {
    onActivate: (id) => draw(palette, id, chats),
    onClose: (id) => draw(palette, activeId === id ? null : activeId, chats.filter((c) => c.id !== id)),
  }, document);
  window.__swipeIds = chats.map((c) => c.id);
  window.__swipeActive = activeId;
  window.__swipeRedraw = (id) => draw(palette, id, chats);
}

function start(palette) {
  const list = palette && Array.isArray(palette.professions) ? palette.professions : [];
  // Without a colour list the demo still draws, with chat names only and the note on each card.
  const ids = list.length ? list.map((p) => p.id) : ['ceo', 'developer', 'security', 'operator'];
  const demo = ids.slice(0, 4).map((id, i) => ({ id: 'demo-' + id, title: 'Chat ' + (i + 1), profession: id, state: i === 1 ? { needsOwner: true, opened: false } : {} }));
  demo.push({ id: 'demo-unknown', title: 'Chat ' + (demo.length + 1), profession: 'not-a-profession', state: {} });
  draw(palette, demo.length ? demo[0].id : null, demo);
  attachSwipe(document.getElementById('swipe-area'), (dir) => {
    const next = nextActive(window.__swipeIds, window.__swipeActive, dir);
    window.__swipeRedraw(next);
  });
  drawList(document.getElementById('by-profession'), palette, list.map((p) => ({ id: 'p-' + p.id, title: p.label, profession: p.id, state: {} })));
  drawList(document.getElementById('by-state'), palette, STATES.map(([label, state], i) => ({ id: 's-' + i, title: label, profession: list.length ? list[0].id : '', state })));
  note('The owner approves these previews before the build is final. Starting values: swipe 48 px, tile 112 x 56 px.');
}

watchReducedMotion(window, (v) => { reduced = v; });

fetch('professions.json')
  .then((r) => {
    if (!r.ok) throw new Error('HTTP ' + r.status);
    return r.json();
  })
  .then(start)
  .catch((e) => {
    // The colour list could not be read: the cards still show the chat name, with no colour and a note.
    start(null);
    note('The colour list could not be read (' + e.message + '); cards show the chat name only. Reload the page to try again.');
  });
