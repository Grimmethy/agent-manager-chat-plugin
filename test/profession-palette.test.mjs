import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { MIN_DISTANCE, isHex, distance, textColourOn, validatePalette, previewRows, renderPreview } from '../static/profession-palette.js';

const DATA = JSON.parse(readFileSync(fileURLToPath(new URL('../static/professions.json', import.meta.url)), 'utf8'));
const IDS = ['ceo', 'developer', 'security', 'operator', 'community-manager', 'creative', 'marketing', 'customer-service', 'shopkeeper', 'accountant', 'conversational', 'cletus-handler'];
const clone = () => JSON.parse(JSON.stringify(DATA));

test('the shipped list has the twelve professions in order, each with a label and a hex colour', () => {
  assert.deepEqual(DATA.professions.map((p) => p.id), IDS);
  for (const p of DATA.professions) {
    assert.ok(p.label.trim(), p.id);
    assert.ok(isHex(p.colour), p.id);
  }
});

test('the three reserved colours are orange, red and grey', () => {
  assert.deepEqual(DATA.reserved.map((r) => r.id), ['critical', 'edits-on', 'disconnected']);
  assert.deepEqual(DATA.reserved.map((r) => r.name), ['orange', 'red', 'grey']);
});

test('no profession uses a reserved colour or comes near one', () => {
  for (const p of DATA.professions) {
    for (const r of DATA.reserved) {
      assert.notEqual(p.colour.toUpperCase(), r.colour.toUpperCase(), p.id + ' uses ' + r.id);
      assert.ok(distance(p.colour, r.colour) >= MIN_DISTANCE, p.id + ' is near ' + r.id);
    }
  }
});

test('every profession colour is distinct from every other', () => {
  const colours = DATA.professions.map((p) => p.colour.toUpperCase());
  assert.equal(new Set(colours).size, colours.length);
  for (let i = 0; i < DATA.professions.length; i++) {
    for (let j = i + 1; j < DATA.professions.length; j++) {
      assert.ok(distance(DATA.professions[i].colour, DATA.professions[j].colour) >= MIN_DISTANCE, DATA.professions[i].id + ' / ' + DATA.professions[j].id);
    }
  }
});

test('gold stays clearly apart from the critical orange', () => {
  const gold = DATA.professions.find((p) => p.id === 'ceo').colour;
  const orange = DATA.reserved.find((r) => r.id === 'critical').colour;
  assert.ok(distance(gold, orange) >= MIN_DISTANCE);
});

test('the shipped list has no problems', () => {
  assert.deepEqual(validatePalette(DATA), []);
});

test('validatePalette names each kind of problem', () => {
  assert.equal(validatePalette(null).length, 1);
  let d = clone(); d.professions[1].colour = d.reserved[0].colour;
  assert.ok(validatePalette(d).some((m) => m.includes('developer') && m.includes('reserved critical')));
  d = clone(); d.professions[1].colour = d.professions[2].colour;
  assert.ok(validatePalette(d).some((m) => m.includes('developer and security are too close')));
  d = clone(); d.professions[0].colour = '#FF8800';
  assert.ok(validatePalette(d).some((m) => m.includes('ceo is too close to the reserved critical')));
  d = clone(); d.professions[3].colour = 'green';
  assert.ok(validatePalette(d).some((m) => m.includes('operator has no valid colour')));
  d = clone(); d.professions[4].id = 'ceo';
  assert.ok(validatePalette(d).some((m) => m.includes('repeated profession id ceo')));
  d = clone(); d.professions[5].label = ' ';
  assert.ok(validatePalette(d).some((m) => m.includes('creative has no label')));
  d = clone(); d.reserved[2].colour = 'nope';
  assert.ok(validatePalette(d).some((m) => m.includes('reserved colour is not a valid')));
});

test('distance is zero for the same colour and large for black against white', () => {
  assert.equal(distance('#123456', '#123456'), 0);
  assert.ok(distance('#000000', '#FFFFFF') > 90);
});

test('text colour is black on light swatches and white on dark ones', () => {
  assert.equal(textColourOn('#FFFFFF'), '#000000');
  assert.equal(textColourOn('#A6E22E'), '#000000');
  assert.equal(textColourOn('#2F6FDE'), '#FFFFFF');
  assert.equal(textColourOn('#7A7A2A'), '#FFFFFF');
});

test('previewRows: one row per profession with its name and colour', () => {
  const rows = previewRows(DATA);
  assert.equal(rows.length, 12);
  assert.equal(rows[0].label, 'CEO');
  assert.equal(rows[0].colour, '#D8C45C');
  assert.equal(rows[0].note, '');
});

test('previewRows: a colour that cannot be drawn keeps the name, has no colour and carries a note', () => {
  const d = clone(); d.professions[2].colour = 'teal-ish';
  const row = previewRows(d)[2];
  assert.equal(row.label, 'Security');
  assert.equal(row.colour, null);
  assert.match(row.note, /next refresh/);
  assert.equal(previewRows(null).length, 0);
  assert.equal(previewRows({ professions: [null] })[0].label, 'Unknown profession');
});

// A tiny stand-in for the document: just enough for renderPreview.
function fakeDoc() {
  const make = (tag) => ({ tag, children: [], style: {}, dataset: {}, className: '', textContent: '', appendChild(c) { this.children.push(c); } });
  return { createElement: make };
}

test('renderPreview: one list of swatches, name in each, then the reserved line', () => {
  const doc = fakeDoc();
  const root = doc.createElement('div');
  renderPreview(root, DATA, doc);
  const [list, reserved] = root.children;
  assert.equal(list.children.length, 12);
  assert.equal(list.children[0].style.background, '#D8C45C');
  assert.equal(list.children[0].children[0].textContent, 'CEO');
  assert.match(reserved.textContent, /Critical \(orange\), Edits on \(red\), Disconnected \(grey\)/);
});

test('renderPreview: a row with no valid colour shows the name and the note, with no background', () => {
  const doc = fakeDoc();
  const root = doc.createElement('div');
  const d = clone(); d.professions[0].colour = null;
  renderPreview(root, d, doc);
  const li = root.children[0].children[0];
  assert.equal(li.style.background, undefined);
  assert.equal(li.children[0].textContent, 'CEO');
  assert.match(li.children[1].textContent, /next refresh/);
});
