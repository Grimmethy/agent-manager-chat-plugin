// Stop and End for a chat's running turn: the store and wording of static/stop-view.js, the mini tile's buttons, and source-text checks of
// the wiring (no test loads static/chat.js). No browser, no network: the stop request is a stand-in function.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRunStore } from '../static/stop-view.js';
import { renderMiniMount } from '../static/mini-card.js';

const answer = (status, body) => async () => ({ status, json: async () => body });
const nothing = () => {};

test('a chat with no turn shows nothing; a turn streamed here or listed as busy shows Stop and End', () => {
  const s = createRunStore();
  assert.deepEqual(s.view('a', false), { show: false, showStop: false, stopLabel: 'Stop', stopDisabled: false, note: '' });
  assert.equal(s.view('a', true).showStop, true);
  s.started('a');
  assert.equal(s.view('a', false).showStop, true);
  s.finished('a');
  assert.equal(s.view('a', false).show, false);
});

test('Stop POSTs api/chat/<id>/stop once and shows Stopping until the stopped frame', async () => {
  const s = createRunStore(); const calls = []; const seen = [];
  s.started('a b');
  const fetchFn = async (url, options) => { calls.push([url, options.method]); return { status: 200, json: async () => ({ status: 'stopping' }) }; };
  const first = s.stop('a b', fetchFn, () => seen.push(s.view('a b', false).stopLabel));
  await s.stop('a b', fetchFn, nothing);
  await first;
  assert.deepEqual(calls, [['api/chat/a%20b/stop', 'POST']]);
  assert.deepEqual(seen, ['Stopping…', 'Stopping…']);
  assert.equal(s.view('a b', false).stopDisabled, true);
  s.sawStopped('a b'); s.finished('a b');
  assert.deepEqual(s.view('a b', false), { show: false, showStop: false, stopLabel: 'Stop', stopDisabled: false, note: '' });
});

test('a stream that ends with no stopped frame after Stop says Stop failed and keeps End', async () => {
  const s = createRunStore();
  s.started('a');
  await s.stop('a', answer(200, { status: 'stopping' }), nothing);
  s.finished('a');
  assert.deepEqual(s.view('a', false), { show: true, showStop: false, stopLabel: 'Stop', stopDisabled: false, note: 'Stop failed: the reply ended without stopping' });
});

test('a stream that ends with nobody asking to stop says nothing', () => {
  const s = createRunStore();
  s.started('a'); s.finished('a');
  assert.equal(s.view('a', false).note, '');
});

test('a refused or unanswered stop says Stop failed with the reason, and Stop can be tried again', async () => {
  const cases = [
    [answer(404, null), 'Stop failed: no reply is running for this chat'],
    [answer(500, { error: 'x' }), 'Stop failed: HTTP 500'],
    [answer(200, { status: 'other' }), 'Stop failed: HTTP 200'],
    [answer(200, null), 'Stop failed: HTTP 200'],
    [async () => { throw new Error('down'); }, 'Stop failed: no answer from the chat plugin'],
  ];
  for (const [fetchFn, note] of cases) {
    const s = createRunStore(); let redraws = 0;
    s.started('a');
    await s.stop('a', fetchFn, () => { redraws++; });
    const v = s.view('a', false);
    assert.equal(v.note, note);
    assert.equal(v.showStop, true);
    assert.equal(v.stopDisabled, false);
    assert.equal(redraws, 2);
    s.finished('a');
    assert.equal(s.view('a', false).note, note, 'the reason stays after the stream ends');
  }
});

test('a late answer changes nothing after the stopped frame or after a newer turn', async () => {
  for (const between of [(s) => s.sawStopped('a'), (s) => { s.finished('a'); s.started('a'); }]) {
    const s = createRunStore(); let release;
    s.started('a');
    const pending = s.stop('a', () => new Promise((r) => { release = r; }), nothing);
    between(s);
    release({ status: 404, json: async () => null });
    await pending;
    assert.equal(s.view('a', false).note, '');
  }
});

test('a new turn and forget clear an old failure', async () => {
  const s = createRunStore();
  await s.stop('a', answer(404, null), nothing);
  assert.equal(s.view('a', false).show, true);
  s.started('a');
  assert.equal(s.view('a', false).note, '');
  s.finished('a');
  await s.stop('a', answer(404, null), nothing);
  s.forget('a');
  assert.equal(s.view('a', false).show, false);
});

test('a chat this page does not stream drops its Stopping once the list says it is idle, and a streamed one does not', async () => {
  const s = createRunStore();
  await s.stop('a', answer(200, { status: 'stopping' }), nothing);
  assert.equal(s.view('a', true).stopLabel, 'Stopping…');
  s.idle('a');
  assert.equal(s.view('a', true).stopLabel, 'Stop');
  s.started('b');
  await s.stop('b', answer(200, { status: 'stopping' }), nothing);
  s.idle('b');
  assert.equal(s.view('b', false).stopLabel, 'Stopping…');
});

function fakeDoc() {
  return { createElement: (tag) => ({ tag, children: [], attrs: {}, dataset: {}, style: { setProperty() {} }, className: '', textContent: '',
    appendChild(c) { this.children.push(c); }, setAttribute(k, v) { this.attrs[k] = v; } }) };
}

test('a busy flag read before the turn ended does not bring the buttons back; the next idle list reading ends that', async () => {
  const s = createRunStore();
  s.started('a'); s.finished('a');
  assert.equal(s.view('a', true).show, false);
  s.idle('a');
  assert.equal(s.view('a', true).showStop, true);
  await s.stop('b', answer(404, null), nothing);
  assert.equal(s.view('b', true).showStop, false, 'told that nothing runs');
  assert.equal(s.view('b', true).show, true);
});

test('a mini tile with a running turn gets Stop and End; an idle tile gets neither; a failed stop keeps End and the words', () => {
  const doc = fakeDoc(); const box = doc.createElement('div'); const calls = [];
  const views = {
    b: { show: true, showStop: true, stopLabel: 'Stop', stopDisabled: false, note: '' },
    c: { show: false, showStop: false, stopLabel: 'Stop', stopDisabled: false, note: '' },
    d: { show: true, showStop: false, stopLabel: 'Stop', stopDisabled: false, note: 'Stop failed: HTTP 500' },
    e: { show: true, showStop: true, stopLabel: 'Stopping…', stopDisabled: true, note: '' },
  };
  renderMiniMount({ box, rows: ['a', 'b', 'c', 'd', 'e'].map((id) => ({ id, title: id.toUpperCase() })), activeId: 'a', palette: null, handlers: {},
    run: { view: (id) => views[id], onStop: (id) => calls.push('stop ' + id), onEnd: (id) => calls.push('end ' + id) }, doc });
  const [b, c, d, e] = box.children[0].children;
  const controls = (tile) => (tile.children[2] ? tile.children[2].children : []);
  assert.deepEqual(controls(b).map((x) => x.textContent), ['Stop', 'End']);
  assert.match(b.className, /has-run/);
  controls(b)[0].onclick(); controls(b)[1].onclick();
  assert.deepEqual(calls, ['stop b', 'end b']);
  assert.equal(controls(b)[0].attrs.disabled, undefined);
  assert.equal(c.children.length, 2);
  assert.doesNotMatch(c.className, /has-run/);
  assert.deepEqual(controls(d).map((x) => x.textContent), ['End', 'Stop failed: HTTP 500']);
  assert.equal(controls(e)[0].attrs.disabled, 'disabled');
});

const read = (path) => readFileSync(new URL('../' + path, import.meta.url), 'utf8');
const chatJs = read('static/chat.js');
const multiJs = read('static/multi-chat.js');

test('the pane reports its turn to the store: start, the stopped frame and the end of the stream', () => {
  const send = chatJs.slice(chatJs.indexOf('  async send() {'), chatJs.indexOf('  async toggleReserve() {'));
  assert.match(send, /runStore\.started\(session\.id\);/);
  assert.match(send, /evt\.type === 'stopped'\) \{\s*runStore\.sawStopped\(session\.id\);/);
  assert.match(send, /\} finally \{\s*runStore\.finished\(session\.id\);/);
});

test('the header band draws the buttons beside the Edits mark and listens for them', () => {
  const band = chatJs.slice(chatJs.indexOf('  renderEditsBand() {'), chatJs.indexOf('\n  }\n', chatJs.indexOf('  renderEditsBand() {')));
  assert.match(band, /this\.bandEl\.hidden = !band\.show && !run\.show;/);
  assert.match(band, /if \(run\.show\) this\.appendRunControls\(run\);/);
  assert.match(chatJs, /this\.bandEl\.addEventListener\('click', \(ev\) => this\.onRunClick\(ev\)\);/);
  assert.match(chatJs, /if \(target\.closest\('\.chat-stop-btn'\)\) this\.stopRun\(\);\s*else if \(target\.closest\('\.chat-end-btn'\)\) this\.endRun\(\);/);
});

test('the multi-chat page passes End to closeChat, hands the busy flag to each pane and Stop and End to the tiles', () => {
  assert.match(multiJs, /onRunChange: refreshSwitcher, onEnd: closeChat \}/);
  assert.match(multiJs, /for \(const p of livePanes\) p\.setRowBusy\(rowBusy\(p\.sessionId\)\);/);
  assert.match(multiJs, /run: \{ view: runFor, onStop: stopChat, onEnd: closeChat \}/);
  assert.match(multiJs, /runStore\.forget\(id\);/);
});

test('the styles are in files the page links, and every button is at least 44 px', () => {
  const html = read('templates/chat.html');
  assert.match(html, /href="static\/chat\.css"/);
  assert.match(html, /href="static\/mini-card\.css"/);
  assert.match(read('static/chat.css'), /\.chat-run-btn \{[^}]*min-width: 64px; min-height: 44px/);
  assert.match(read('static/mini-card.css'), /\.mini-run button \{[^}]*min-width: 44px; min-height: 44px/);
});

test('no timer in stop-view.js', () => {
  assert.doesNotMatch(read('static/stop-view.js'), /setInterval\(|setTimeout\(/);
});
