import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { REDUCED_MOTION_QUERY, EFFECT_CLASSES, readReducedMotion, motionAllowed, effectsFor, applyEffects, watchReducedMotion } from '../static/chat-effects.js';

const read = (rel) => readFileSync(fileURLToPath(new URL(rel, import.meta.url)), 'utf8');
const CSS = read('../static/chat-effects.css');
const JS = read('../static/chat-effects.js');
const PALETTE = JSON.parse(read('../static/professions.json'));
// A header band marker must fit the band at 375 px: 14 characters at 12 px is about 100 px of the roughly 350 px usable.
const MARKER_MAX = 14;

const win = (matches) => ({ matchMedia: () => ({ matches, addEventListener() {}, removeEventListener() {} }) });

test('readReducedMotion: true, false, and null when it cannot be read', () => {
  assert.equal(readReducedMotion(win(true)), true);
  assert.equal(readReducedMotion(win(false)), false);
  assert.equal(readReducedMotion(null), null);
  assert.equal(readReducedMotion({}), null);
  assert.equal(readReducedMotion({ matchMedia: () => { throw new Error('no'); } }), null);
  assert.equal(readReducedMotion({ matchMedia: () => ({}) }), null);
  assert.equal(REDUCED_MOTION_QUERY, '(prefers-reduced-motion: reduce)');
});

test('motionAllowed: only an explicit false allows motion', () => {
  assert.equal(motionAllowed(false), true);
  assert.equal(motionAllowed(true), false);
  assert.equal(motionAllowed(null), false);
  assert.equal(motionAllowed(undefined), false);
});

test('shake runs while the chat needs the owner and is not opened, and stops when it is opened', () => {
  assert.deepEqual(effectsFor({ needsOwner: true, opened: false }, false).classes, ['fx-shake']);
  assert.deepEqual(effectsFor({ needsOwner: true, opened: true }, false).classes, []);
  assert.deepEqual(effectsFor({ needsOwner: false }, false).classes, []);
  assert.equal(effectsFor({ needsOwner: true }, false).marker, null);
});

test('reduced motion (or an unreadable setting) swaps the shake for the static marker', () => {
  for (const reduced of [true, null]) {
    const e = effectsFor({ needsOwner: true, opened: false }, reduced);
    assert.deepEqual(e.classes, ['fx-needs-marker']);
    assert.equal(e.marker, 'needs you');
    assert.equal(e.motion, false);
  }
});

test('the chat that holds the critical slot has a steady orange border', () => {
  assert.deepEqual(effectsFor({ critical: 'own' }, false).classes, ['fx-critical']);
  assert.deepEqual(effectsFor({ critical: 'own' }, true).classes, ['fx-critical']);
});

test('another chat holding the slot pulses, or shows a static marker with reduced motion', () => {
  assert.deepEqual(effectsFor({ critical: 'other' }, false).classes, ['fx-critical-pulse']);
  const still = effectsFor({ critical: 'other' }, true);
  assert.deepEqual(still.classes, ['fx-critical-static']);
  assert.equal(still.marker, 'critical');
  assert.deepEqual(effectsFor({ critical: 'other' }, null).classes, ['fx-critical-static']);
  assert.deepEqual(effectsFor({ critical: 'none' }, false).classes, []);
});

test('a disconnected chat is grey with the word, whatever else is true, and never shakes or pulses', () => {
  for (const reduced of [false, true, null]) {
    const e = effectsFor({ disconnected: true, needsOwner: true, opened: false, critical: 'other' }, reduced);
    assert.deepEqual(e.classes, ['fx-disconnected']);
    assert.equal(e.word, 'disconnected');
    assert.equal(e.marker, 'disconnected');
  }
});

test('every marker fits the header band', () => {
  const states = [{ needsOwner: true }, { critical: 'other' }, { disconnected: true }];
  for (const s of states) for (const r of [true, null]) {
    const m = effectsFor(s, r).marker;
    assert.ok(m && m.length <= MARKER_MAX, String(m));
  }
});

test('effectsFor tolerates a missing state', () => {
  assert.deepEqual(effectsFor(null, false).classes, []);
  assert.deepEqual(effectsFor(undefined, null).classes, []);
});

function fakeEl() {
  const set = new Set(['keep', 'fx-shake']);
  return { classList: { add: (c) => set.add(c), remove: (c) => set.delete(c), has: (c) => set.has(c) }, dataset: {}, set };
}

test('applyEffects clears the old effect classes, adds the new ones and keeps other classes', () => {
  const el = fakeEl();
  applyEffects(el, effectsFor({ disconnected: true }, false));
  assert.deepEqual([...el.set].sort(), ['fx-disconnected', 'keep']);
  assert.equal(el.dataset.fxMarker, 'disconnected');
  applyEffects(el, effectsFor({}, false));
  assert.deepEqual([...el.set], ['keep']);
  assert.equal(el.dataset.fxMarker, '');
  assert.ok(EFFECT_CLASSES.includes('fx-shake'));
});

test('watchReducedMotion reports now, then on the change event, and stops when told', () => {
  const listeners = [];
  const query = { matches: false, addEventListener: (_t, h) => listeners.push(h), removeEventListener: (_t, h) => listeners.splice(listeners.indexOf(h), 1) };
  const w = { matchMedia: () => query };
  const seen = [];
  const stop = watchReducedMotion(w, (v) => seen.push(v));
  assert.deepEqual(seen, [false]);
  query.matches = true; listeners[0]();
  assert.deepEqual(seen, [false, true]);
  stop();
  assert.equal(listeners.length, 0);
});

test('watchReducedMotion with no readable setting reports null once and does not throw', () => {
  const seen = [];
  const stop = watchReducedMotion({}, (v) => seen.push(v));
  assert.deepEqual(seen, [null]);
  stop();
});

test('the reserved colours in the CSS tokens are the ones in professions.json', () => {
  const colour = (id) => PALETTE.reserved.find((r) => r.id === id).colour.toUpperCase();
  assert.match(CSS, new RegExp('--fx-critical:\\s*' + colour('critical'), 'i'));
  assert.match(CSS, new RegExp('--fx-disconnected:\\s*' + colour('disconnected'), 'i'));
});

test('the shake only transforms (no layout properties), repeats forever, and the host clips overhang', () => {
  const block = CSS.match(/@keyframes fx-shake \{[\s\S]*?\n\}/)[0];
  assert.match(block, /translateX/);
  for (const bad of ['margin', 'left', 'right', 'width', 'padding', 'top']) assert.ok(!block.includes(bad), bad);
  assert.match(CSS, /\.fx-shake \{[^}]*infinite/);
  assert.match(CSS, /\.chat-fx-host \{ overflow-x: clip; \}/);
  const distance = CSS.match(/--fx-shake-distance:\s*(\d+)px/);
  assert.ok(distance && Number(distance[1]) <= 4);
});

test('the pulse is slow and dims the orange without leaving it', () => {
  assert.match(CSS, /--fx-pulse-duration:\s*4s/);
  assert.match(CSS, /\.fx-critical-pulse \{[^}]*infinite/);
  const dim = CSS.match(/--fx-pulse-dim:\s*([0-9.]+)/);
  assert.ok(dim && Number(dim[1]) > 0 && Number(dim[1]) < 1);
});

test('disconnected is grey and desaturated; the system setting also stops the animation in CSS', () => {
  assert.match(CSS, /\.fx-disconnected \{ border: [^;]*var\(--fx-disconnected\)/);
  assert.match(CSS, /\.fx-disconnected \.chat-header-band[^{]*\{ filter: saturate\(var\(--fx-desaturate\)\)/);
  assert.match(CSS, /@media \(prefers-reduced-motion: reduce\) \{\s*\.fx-shake, \.fx-critical-pulse \{ animation: none; \}/);
});

test('the marker truncates instead of widening the band', () => {
  assert.match(CSS, /\.chat-fx-marker \{[^}]*max-width: 40%[^}]*text-overflow: ellipsis/);
});

test('EFFECT_CLASSES is exactly the six class names the CSS styles', () => {
  assert.deepEqual(EFFECT_CLASSES, ['fx-shake', 'fx-critical', 'fx-critical-pulse', 'fx-critical-static', 'fx-needs-marker', 'fx-disconnected']);
});

test('motionAllowed allows motion only for the boolean false, not other falsy values', () => {
  for (const v of [0, '', NaN, 'false', {}]) assert.equal(motionAllowed(v), false, String(v));
});

test('effectsFor returns the full result for every state and setting combination', () => {
  const rows = [
    [{}, false, [], null],
    [{}, true, [], null],
    [{}, null, [], null],
    [{ critical: 'own' }, false, ['fx-critical'], null],
    [{ critical: 'own' }, true, ['fx-critical'], null],
    [{ critical: 'own' }, null, ['fx-critical'], null],
    [{ critical: 'other' }, false, ['fx-critical-pulse'], null],
    [{ critical: 'other' }, true, ['fx-critical-static'], 'critical'],
    [{ critical: 'other' }, null, ['fx-critical-static'], 'critical'],
    [{ needsOwner: true, opened: false }, false, ['fx-shake'], null],
    [{ needsOwner: true, opened: false }, true, ['fx-needs-marker'], 'needs you'],
    [{ needsOwner: true, opened: false }, null, ['fx-needs-marker'], 'needs you'],
    [{ needsOwner: true, opened: true }, false, [], null],
    [{ needsOwner: true, opened: true }, true, [], null],
    [{ critical: 'own', needsOwner: true, opened: false }, false, ['fx-critical', 'fx-shake'], null],
    [{ critical: 'own', needsOwner: true, opened: false }, true, ['fx-critical', 'fx-needs-marker'], 'needs you'],
    [{ disconnected: true, critical: 'own', needsOwner: true, opened: false }, false, ['fx-disconnected'], 'disconnected'],
    [{ disconnected: true, critical: 'other' }, true, ['fx-disconnected'], 'disconnected'],
    [{ disconnected: true }, null, ['fx-disconnected'], 'disconnected'],
  ];
  for (const [state, reduced, classes, marker] of rows) {
    const word = state.disconnected ? 'disconnected' : '';
    assert.deepEqual(effectsFor(state, reduced), { classes, marker, word, motion: reduced === false }, JSON.stringify([state, reduced]));
  }
});

test('applyEffects removes every old effect class, adds the new one and writes the marker value exactly', () => {
  const set = new Set(['keep', 'fx-shake', 'fx-critical-pulse']);
  const el = { classList: { add: (c) => set.add(c), remove: (c) => set.delete(c), has: (c) => set.has(c) }, dataset: {} };
  applyEffects(el, effectsFor({ critical: 'own' }, false));
  assert.deepEqual([...set].sort(), ['fx-critical', 'keep']);
  assert.equal(el.dataset.fxMarker, '');
  applyEffects(el, effectsFor({ critical: 'other' }, true));
  assert.deepEqual([...set].sort(), ['fx-critical-static', 'keep']);
  assert.equal(el.dataset.fxMarker, 'critical');
  assert.equal(el.classList.has('fx-critical'), false);
});

test('watchReducedMotion adds one change listener and its stop function removes that same listener', () => {
  const added = [];
  const removed = [];
  const query = { matches: false, addEventListener: (t, h) => added.push([t, h]), removeEventListener: (t, h) => removed.push([t, h]) };
  const seen = [];
  const stop = watchReducedMotion({ matchMedia: () => query }, (v) => seen.push(v));
  assert.equal(added.length, 1);
  assert.equal(added[0][0], 'change');
  query.matches = true;
  added[0][1]();
  assert.deepEqual(seen, [false, true]);
  assert.equal(removed.length, 0);
  stop();
  assert.equal(removed.length, 1);
  assert.equal(removed[0][0], 'change');
  assert.equal(removed[0][1], added[0][1]);
});

test('each reserved id in professions.json has the same colour as its --fx token in the CSS', () => {
  for (const id of ['critical', 'disconnected']) {
    const entry = PALETTE.reserved.find((r) => r.id === id);
    assert.ok(entry, id);
    const m = CSS.match(new RegExp('--fx-' + id + ':\\s*(#[0-9a-fA-F]{3,8})'));
    assert.ok(m, 'token --fx-' + id);
    assert.equal(m[1].toUpperCase(), entry.colour.toUpperCase(), id);
  }
});

test('the module uses no timer and no polling', () => {
  for (const banned of ['setInterval', 'setTimeout', 'requestAnimationFrame']) assert.ok(!JS.includes(banned), banned);
});
