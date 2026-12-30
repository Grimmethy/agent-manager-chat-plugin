// The handoffs line in the session switcher (static/chat.js). The real methods are read from the browser file and run
// against a small fake page: the count, the hidden state, the refresh hook, one Stop press and a failed Stop.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const chatJs = readFileSync(fileURLToPath(new URL('../static/chat.js', import.meta.url)), 'utf8');
const region = (start, end) => {
  const a = chatJs.indexOf(start);
  const b = chatJs.indexOf(end, a + start.length);
  assert.ok(a >= 0 && b > a, `region ${start} .. ${end} not found`);
  return chatJs.slice(a, b);
};
const methods = region('  // Reads the handoff count', '  async _refreshNow() {');

// Builds a class from the real method text, with fetchJson and fetch supplied by the test.
function makeSwitcher({ getJson, postResult }) {
  const calls = { get: 0, post: 0 };
  const fetchJson = async (url) => { calls.get++; assert.equal(url, 'api/chat/handoffs'); return getJson(); };
  const fetch = async (url, opts) => {
    if (opts && opts.method === 'POST') { calls.post++; assert.equal(url, 'api/chat/handoffs/stop'); return postResult(); }
    throw new Error('unexpected fetch ' + url);
  };
  const Cls = new Function('fetchJson', 'fetch', `return (class { ${methods} });`)(fetchJson, fetch);
  const inst = new Cls();
  inst.handoffsLine = { hidden: true };
  inst.handoffsText = { textContent: '' };
  inst.handoffsStop = { disabled: false };
  inst.handoffs = { enabled: false, queued: 0, error: '' };
  return { inst, calls };
}

const okPost = async () => ({ ok: true, status: 200, json: async () => ({ cancelled: 2 }) });

test('the line is hidden when the count is 0', async () => {
  const { inst } = makeSwitcher({ getJson: async () => ({ enabled: true, queued: 0 }), postResult: okPost });
  await inst.readHandoffs();
  assert.equal(inst.handoffsLine.hidden, true);
});

test('the line reads "Handoffs: 2 queued" at 2', async () => {
  const { inst } = makeSwitcher({ getJson: async () => ({ enabled: true, queued: 2 }), postResult: okPost });
  await inst.readHandoffs();
  assert.equal(inst.handoffsLine.hidden, false);
  assert.equal(inst.handoffsText.textContent, 'Handoffs: 2 queued');
});

test('the next list refresh updates the count (2 then 0 hides the line)', async () => {
  const answers = [{ enabled: true, queued: 2 }, { enabled: true, queued: 0 }];
  const { inst, calls } = makeSwitcher({ getJson: async () => answers.shift(), postResult: okPost });
  await inst.readHandoffs();
  assert.equal(inst.handoffsText.textContent, 'Handoffs: 2 queued');
  await inst.readHandoffs();
  assert.equal(inst.handoffsLine.hidden, true);
  assert.equal(calls.get, 2);
});

test('one press of Stop sends exactly one POST and then reads the count again', async () => {
  const { inst, calls } = makeSwitcher({ getJson: async () => ({ enabled: true, queued: 0 }), postResult: okPost });
  await inst.pressHandoffStop();
  assert.equal(calls.post, 1);
  assert.equal(calls.get, 1);
  assert.equal(inst.handoffsStop.disabled, false);
  assert.equal(inst.handoffsLine.hidden, true);
});

test('a failed Stop shows its reason in the line and the button can be pressed again', async () => {
  const failing = async () => ({ ok: false, status: 500, json: async () => ({ ok: false, error: 'boom' }) });
  const { inst, calls } = makeSwitcher({ getJson: async () => ({ enabled: true, queued: 2 }), postResult: failing });
  await inst.pressHandoffStop();
  assert.equal(inst.handoffsText.textContent, 'Stop failed: boom');
  assert.equal(inst.handoffsLine.hidden, false);
  assert.equal(inst.handoffsStop.disabled, false);
  assert.equal(calls.get, 0, 'no count read after a failed press');
});

test('a network failure on Stop is caught and shown', async () => {
  const { inst } = makeSwitcher({ getJson: async () => ({}), postResult: async () => { throw new Error('offline'); } });
  await inst.pressHandoffStop();
  assert.equal(inst.handoffsText.textContent, 'Stop failed: offline');
  assert.equal(inst.handoffsStop.disabled, false);
});

test('_refreshNow reads the count right after the sessions fetch, with no new timer', () => {
  const refresh = region('  async _refreshNow() {', 'this.applyAttention(); // piece 2/10');
  const sessionsAt = refresh.indexOf("fetchJson('api/chat/sessions')");
  const handoffsAt = refresh.indexOf('await this.readHandoffs()');
  assert.ok(sessionsAt >= 0 && handoffsAt > sessionsAt);
  assert.doesNotMatch(methods, /setInterval/);
});

test('the Stop button and the line are wired in the switcher markup', () => {
  assert.match(chatJs, /<div class="chat-handoffs-line" hidden><span class="chat-handoffs-text" role="status"><\/span><button type="button" class="secondary chat-handoffs-stop">Stop<\/button><\/div>/);
  assert.doesNotMatch(methods, /innerHTML/);
});
