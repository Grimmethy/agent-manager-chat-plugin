// Layout checks for the Discord status strip in static/cletus-status.js.
// Uses a fake document and a fetch stub, so it never reaches Discord or the status endpoint.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const SRC = fs.readFileSync(path.join(__dirname, '..', 'static', 'cletus-status.js'), 'utf8');

function makeElement(tag) {
  const el = {
    tagName: tag,
    className: '',
    textContent: '',
    type: '',
    style: { cssText: '' },
    parentNode: null,
    listeners: {},
    addEventListener(name, fn) { this.listeners[name] = fn; },
    remove() { if (this.parentNode) this.parentNode.removeChild(this); },
  };
  return el;
}

// Runs the script in a vm context. `state` is the status JSON the fetch stub returns.
async function runScript(state, rowPresent) {
  const inserted = [];
  const appended = [];
  const row = makeElement('div');
  row.className = 'chat-send-row';
  const rowParent = makeElement('div');
  row.parentNode = rowParent;
  rowParent.insertBefore = (node, ref) => { inserted.push({ node, ref }); node.parentNode = rowParent; };
  const body = makeElement('body');
  body.appendChild = (node) => { appended.push(node); node.parentNode = body; };
  const document = {
    body,
    createElement: (tag) => makeElement(tag),
    querySelector: (sel) => (rowPresent && sel === '.chat-send-row' ? row : null),
  };
  const fetch = async () => ({ ok: true, json: async () => state });
  const context = { document, fetch, console, Error };
  vm.createContext(context);
  vm.runInContext(SRC, context);
  // Let the async IIFE finish its fetch and render.
  await new Promise((resolve) => setImmediate(resolve));
  await new Promise((resolve) => setImmediate(resolve));
  return { inserted, appended, row };
}

test('chip style has no position:fixed and no z-index', () => {
  const styleLine = SRC.split('\n').find((l) => l.includes('chip.style.cssText'));
  assert.ok(styleLine, 'chip.style.cssText assignment must exist');
  // The style string spans two source lines; check the whole assignment block.
  const start = SRC.indexOf('chip.style.cssText');
  const end = SRC.indexOf('chip.addEventListener', start);
  const block = SRC.slice(start, end);
  assert.doesNotMatch(block, /position\s*:\s*fixed/);
  assert.doesNotMatch(block, /z-index/);
});

test('disconnected status inserts the strip before .chat-send-row', async () => {
  const { inserted, appended, row } = await runScript(
    { state: 'disconnected', detail: 'no token' }, true);
  assert.equal(inserted.length, 1);
  assert.equal(inserted[0].ref, row);
  assert.equal(inserted[0].node.textContent, 'Cletus on Discord: disconnected - no token');
  assert.equal(appended.length, 0);
});

test('disconnected status falls back to body when the send row is absent', async () => {
  const { inserted, appended } = await runScript({ state: 'disconnected' }, false);
  assert.equal(inserted.length, 0);
  assert.equal(appended.length, 1);
});

test('connected status adds no element', async () => {
  const { inserted, appended } = await runScript({ state: 'connected' }, true);
  assert.equal(inserted.length, 0);
  assert.equal(appended.length, 0);
});

test('connecting status adds no element', async () => {
  const { inserted, appended } = await runScript({ state: 'connecting' }, true);
  assert.equal(inserted.length, 0);
  assert.equal(appended.length, 0);
});
