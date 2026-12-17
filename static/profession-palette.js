// DOM-light helpers for the profession colour preview. The colours live in static/professions.json (one list, read by
// the chat plugin, the dashboard and the concerns tab); this module only checks them and decides what each preview row shows.
// Pure functions except renderPreview(), which only builds elements. No timers, no polling: the page draws once per load.
// Tested with `node --test` (test/profession-palette.test.mjs).

// Two colours closer than this (CIE76 distance in Lab) are treated as the same colour.
export const MIN_DISTANCE = 30;

const HEX = /^#[0-9A-Fa-f]{6}$/;

export function isHex(value) {
  return typeof value === 'string' && HEX.test(value);
}

function toLinear(c) {
  return c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
}

function luminance(hex) {
  const [r, g, b] = [1, 3, 5].map((i) => toLinear(parseInt(hex.slice(i, i + 2), 16) / 255));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function toLab(hex) {
  const [r, g, b] = [1, 3, 5].map((i) => toLinear(parseInt(hex.slice(i, i + 2), 16) / 255));
  const x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047;
  const y = 0.2126 * r + 0.7152 * g + 0.0722 * b;
  const z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883;
  const f = (t) => (t > 0.008856 ? Math.cbrt(t) : 7.787 * t + 16 / 116);
  return [116 * f(y) - 16, 500 * (f(x) - f(y)), 200 * (f(y) - f(z))];
}

export function distance(hexA, hexB) {
  const a = toLab(hexA);
  const b = toLab(hexB);
  return Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
}

// Black or white text, whichever reads better on the colour.
export function textColourOn(hex) {
  return luminance(hex) > 0.35 ? '#000000' : '#FFFFFF';
}

// A list of problems (empty = fine): a bad shape, a bad hex, a repeated id, two professions too close, a profession too close to a reserved colour.
export function validatePalette(data) {
  const problems = [];
  const professions = data && Array.isArray(data.professions) ? data.professions : null;
  const reserved = data && Array.isArray(data.reserved) ? data.reserved : null;
  if (!professions || !reserved) return ['the palette needs a professions list and a reserved list'];
  const ids = new Set();
  const usable = [];
  for (const p of professions) {
    if (!p || typeof p.id !== 'string' || !p.id) { problems.push('a profession has no id'); continue; }
    if (ids.has(p.id)) problems.push('repeated profession id ' + p.id);
    ids.add(p.id);
    if (typeof p.label !== 'string' || !p.label.trim()) problems.push(p.id + ' has no label');
    if (!isHex(p.colour)) { problems.push(p.id + ' has no valid colour'); continue; }
    usable.push(p);
  }
  const usableReserved = reserved.filter((r) => r && isHex(r.colour));
  if (usableReserved.length !== reserved.length) problems.push('a reserved colour is not a valid colour');
  for (let i = 0; i < usable.length; i++) {
    for (let j = i + 1; j < usable.length; j++) {
      if (distance(usable[i].colour, usable[j].colour) < MIN_DISTANCE) problems.push(usable[i].id + ' and ' + usable[j].id + ' are too close');
    }
    for (const r of usableReserved) {
      if (distance(usable[i].colour, r.colour) < MIN_DISTANCE) problems.push(usable[i].id + ' is too close to the reserved ' + r.id);
    }
  }
  return problems;
}

// One row per profession, in list order: the name always, the colour only when it is a valid hex. A row that cannot be drawn
// keeps its name, has no colour and says so; the next page load draws it again.
export function previewRows(data) {
  const professions = data && Array.isArray(data.professions) ? data.professions : [];
  return professions.map((p) => {
    const label = p && typeof p.label === 'string' && p.label.trim() ? p.label : (p && p.id) || 'Unknown profession';
    if (p && isHex(p.colour)) {
      return { id: p.id, label, colour: p.colour, textColour: textColourOn(p.colour), colourName: p.name || '', note: '' };
    }
    return { id: p && p.id, label, colour: null, textColour: null, colourName: '', note: 'No colour to show yet; it will be drawn on the next refresh.' };
  });
}

// One column of full-width swatches, each with the profession name (the band text always names the profession), then the reserved colours.
export function renderPreview(root, data, doc) {
  const d = doc || root.ownerDocument;
  root.textContent = '';
  const list = d.createElement('ul');
  list.className = 'palette-list';
  for (const row of previewRows(data)) {
    const li = d.createElement('li');
    li.className = 'palette-swatch';
    li.dataset.profession = String(row.id);
    if (row.colour) {
      li.style.background = row.colour;
      li.style.color = row.textColour;
    }
    const name = d.createElement('strong');
    name.textContent = row.label;
    li.appendChild(name);
    const detail = d.createElement('span');
    detail.textContent = row.colour ? row.colour + (row.colourName ? ' ' + row.colourName : '') : row.note;
    li.appendChild(detail);
    list.appendChild(li);
  }
  root.appendChild(list);
  const reserved = d.createElement('p');
  reserved.className = 'palette-reserved';
  const items = data && Array.isArray(data.reserved) ? data.reserved : [];
  reserved.textContent = 'Reserved, never a profession colour: ' + items.map((r) => r.label + ' (' + (r.name || r.colour) + ')').join(', ') + '.';
  root.appendChild(reserved);
}
