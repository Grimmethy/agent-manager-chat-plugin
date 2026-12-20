// Usage dial: two rings per account (5-hour blue, weekly purple) showing utilization against rate limits,
// with the reset time under each ring. Pure helpers first; mountUsageDial() is the only place that touches a DOM
// container or an event target. No polling and no timers. It re-renders only when the event payload changes.
//
// Utilization scale: fraction (0-1) or percent (0-100) -- UNVERIFIED. To be checked against the Claude phone app before wiring.
// Until that check is done, toFraction() assumes a fraction by default; pass scale 'percent' to convert from 0-100.
//
// Event contract (rate_limit_event, CustomEvent on window, payload in event.detail):
//   { grimmAvailable: boolean, accounts: [ { label, unifiedWindows: { five_hour: {utilization, resetsAt, status}, seven_day: {...} } } ] }
// Account labels come from the payload, never from code.

export const COLOR_FIVE_HOUR = '#3b82f6'; // blue
export const COLOR_SEVEN_DAY = '#8b5cf6'; // purple
export const EVENT_NAME = 'rate_limit_event';

export const STATE_MESSAGES = {
  'grimm-unavailable': 'Grimm unavailable',
  'no-data': 'No data',
  'both-out': 'Both accounts out',
};

// Converts a utilization value to 0-1 for display. Clamped. Returns null when the value is not a number.
export function toFraction(utilization, scale = 'fraction') {
  if (typeof utilization !== 'number' || !Number.isFinite(utilization)) return null;
  const f = scale === 'percent' ? utilization / 100 : utilization;
  return Math.min(1, Math.max(0, f));
}

// Base (track) color = the window with the smaller utilization; fill (arc) color = the window closer to running out.
// Ties: the five-hour window is the fill.
export function pickColors(fiveHour, sevenDay) {
  const f = toFraction(fiveHour?.utilization) ?? 0;
  const s = toFraction(sevenDay?.utilization) ?? 0;
  if (s > f) return { base: COLOR_FIVE_HOUR, fill: COLOR_SEVEN_DAY };
  return { base: COLOR_SEVEN_DAY, fill: COLOR_FIVE_HOUR };
}

// Formats a reset time as 'YYYY-MM-DD HH:MM UTC'. Returns '--' for a missing or invalid value.
export function formatReset(resetsAt) {
  if (resetsAt === null || resetsAt === undefined || resetsAt === '') return '--';
  const d = new Date(resetsAt);
  if (Number.isNaN(d.getTime())) return '--';
  return d.toISOString().slice(0, 16).replace('T', ' ') + ' UTC';
}

// Decides which failure state (or 'ok') the payload is in.
//   grimm-unavailable: payload says Grimm is not available
//   no-data:           no payload, or no accounts in it
//   both-out:          every account has both windows out (status 'rejected' or utilization >= 1)
//   ok:                otherwise
export function resolveState(payload) {
  if (!payload || typeof payload !== 'object') return 'no-data';
  if (payload.grimmAvailable === false) return 'grimm-unavailable';
  const accounts = Array.isArray(payload.accounts) ? payload.accounts : [];
  if (accounts.length === 0) return 'no-data';
  const out = (w) => !!w && (w.status === 'rejected' || (toFraction(w.utilization) ?? 0) >= 1);
  const allOut = accounts.every((a) => out(a?.unifiedWindows?.five_hour) && out(a?.unifiedWindows?.seven_day));
  return allOut ? 'both-out' : 'ok';
}

function esc(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

// One ring: a grey track circle plus the fill arc for the utilization (0-1).
function ring(fraction, color, track) {
  const r = 18;
  const c = 2 * Math.PI * r;
  const f = fraction ?? 0;
  return `<svg class="usage-dial-ring" viewBox="0 0 48 48" width="48" height="48" aria-hidden="true">` +
    `<circle cx="24" cy="24" r="${r}" fill="none" stroke="${esc(track)}" stroke-width="5"/>` +
    `<circle cx="24" cy="24" r="${r}" fill="none" stroke="${esc(color)}" stroke-width="5" ` +
    `stroke-dasharray="${(f * c).toFixed(2)} ${c.toFixed(2)}" transform="rotate(-90 24 24)"/></svg>`;
}

function windowCell(label, w, color, track, closer) {
  const f = toFraction(w?.utilization);
  const pct = f === null ? '--' : Math.round(f * 100) + '%';
  return `<div class="usage-dial-window${closer ? ' usage-dial-closer' : ''}">${ring(f, color, track)}` +
    `<div class="usage-dial-label">${esc(label)} ${esc(pct)}</div>` +
    `<div class="usage-dial-reset">${esc(formatReset(w?.resetsAt))}</div></div>`;
}

// Pure: builds the markup for a payload. No DOM access.
export function renderHtml(payload) {
  const state = resolveState(payload);
  if (state !== 'ok') {
    return `<div class="usage-dial usage-dial-message" data-state="${state}">${esc(STATE_MESSAGES[state])}</div>`;
  }
  const cols = payload.accounts.map((a) => {
    const fh = a?.unifiedWindows?.five_hour;
    const sd = a?.unifiedWindows?.seven_day;
    const { base, fill } = pickColors(fh, sd);
    return `<div class="usage-dial-account"><div class="usage-dial-name">${esc(a?.label)}</div>` +
      `<div class="usage-dial-rings">` +
      windowCell('5h', fh, COLOR_FIVE_HOUR, base, fill === COLOR_FIVE_HOUR) +
      windowCell('wk', sd, COLOR_SEVEN_DAY, base, fill === COLOR_SEVEN_DAY) +
      `</div></div>`;
  });
  return `<div class="usage-dial" data-state="ok">${cols.join('')}</div>`;
}

// Mounts the dial into `container` and subscribes to rate_limit_event on `target` (default: window).
// Re-renders only when the serialized payload changes. Returns an unsubscribe function.
export function mountUsageDial(container, target = globalThis.window) {
  let lastKey = null;
  const draw = (payload) => {
    const key = JSON.stringify(payload ?? null);
    if (key === lastKey) return;
    lastKey = key;
    container.innerHTML = renderHtml(payload);
  };
  draw(null);
  const onEvent = (e) => draw(e?.detail ?? null);
  target.addEventListener(EVENT_NAME, onEvent);
  return () => target.removeEventListener(EVENT_NAME, onEvent);
}
