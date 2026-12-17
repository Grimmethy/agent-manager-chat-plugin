// The chat screen's state effects, decided here and drawn by static/chat-effects.css (spec: docs/chat-effects.md).
// Pure functions, no timers and no polling: the caller applies the result when the state changes (an event), and the CSS
// animation runs by itself until the state changes again. Tested with `node --test` (test/chat-effects.test.mjs).

export const REDUCED_MOTION_QUERY = '(prefers-reduced-motion: reduce)';

// Class names the CSS styles. applyEffects() removes all of them before adding the current ones.
export const EFFECT_CLASSES = ['fx-shake', 'fx-critical', 'fx-critical-pulse', 'fx-critical-static', 'fx-needs-marker', 'fx-disconnected'];

// true = the system asks for reduced motion, false = it does not, null = the setting could not be read.
export function readReducedMotion(win) {
  try {
    if (!win || typeof win.matchMedia !== 'function') return null;
    const query = win.matchMedia(REDUCED_MOTION_QUERY);
    if (!query || typeof query.matches !== 'boolean') return null;
    return query.matches;
  } catch (e) {
    return null;
  }
}

// Motion is used only when the setting was read and says no reduction is wanted. A setting that cannot be read gives the static marker.
export function motionAllowed(reducedMotion) {
  return reducedMotion === false;
}

// state: { needsOwner, opened, disconnected, critical } where critical is 'own' (this chat holds the critical slot),
// 'other' (another chat holds it: transient, shown dimmer) or anything else for none.
// Returns { classes, marker, word, motion }: marker is a short text for the header band (null when none), word is the text a
// disconnected chat always shows.
export function effectsFor(state, reducedMotion) {
  const s = state || {};
  const motion = motionAllowed(reducedMotion);
  const out = { classes: [], marker: null, word: '', motion };
  if (s.disconnected) {
    // A disconnected chat is muted: grey border and header and the word, no shake and no pulse.
    out.classes.push('fx-disconnected');
    out.word = 'disconnected';
    out.marker = 'disconnected';
    return out;
  }
  if (s.critical === 'own') out.classes.push('fx-critical');
  if (s.critical === 'other') {
    out.classes.push(motion ? 'fx-critical-pulse' : 'fx-critical-static');
    if (!motion) out.marker = 'critical';
  }
  if (s.needsOwner && !s.opened) {
    if (motion) {
      out.classes.push('fx-shake');
    } else {
      out.classes.push('fx-needs-marker');
      out.marker = 'needs you';
    }
  }
  return out;
}

// Puts the effect classes on an element (anything with a classList): removes every effect class, adds the current ones.
export function applyEffects(el, effects) {
  for (const c of EFFECT_CLASSES) el.classList.remove(c);
  for (const c of effects.classes) el.classList.add(c);
  if (el.dataset) el.dataset.fxMarker = effects.marker || '';
}

// Calls onChange(value) with the reduced-motion value now and again whenever the system setting changes (a media query
// change event, not a poll). Returns a function that stops listening. An unreadable setting reports null once.
export function watchReducedMotion(win, onChange) {
  onChange(readReducedMotion(win));
  try {
    const query = win.matchMedia(REDUCED_MOTION_QUERY);
    const handler = () => onChange(readReducedMotion(win));
    query.addEventListener('change', handler);
    return () => query.removeEventListener('change', handler);
  } catch (e) {
    return () => {};
  }
}
