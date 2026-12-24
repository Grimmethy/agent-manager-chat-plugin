// chat-restore FF-3: restoreOutcome decides the one line the switcher shows after a restore request.
// sessions-view.js is DOM-free, so the function is called directly.
import test from 'node:test';
import assert from 'node:assert/strict';
import { restoreOutcome } from '../static/sessions-view.js';

test('restoreOutcome is ok only for status 200 with a truthy body.ok', () => {
  assert.equal(restoreOutcome(200, { ok: true }).ok, true);
  assert.equal(restoreOutcome(200, null).ok, false);
  assert.equal(restoreOutcome(200, { ok: false }).ok, false);
  assert.equal(restoreOutcome(200, {}).ok, false);
  assert.equal(restoreOutcome(500, { ok: true }).ok, false);
  assert.equal(restoreOutcome(409, { ok: true }).ok, false);
  assert.equal(restoreOutcome(0, null).ok, false);
});

test('a refused restore says it stays archived and names the HTTP status', () => {
  const r = restoreOutcome(500, null);
  assert.match(r.message, /Not restored, the chat stays archived/);
  assert.match(r.message, /HTTP 500/);
  const named = restoreOutcome(409, { ok: false, reason: 'a chat with this id is already open' });
  assert.match(named.message, /Not restored, the chat stays archived/);
  assert.match(named.message, /a chat with this id is already open/);
});

test('a restore that worked says so', () => {
  assert.equal(restoreOutcome(200, { ok: true }).message, 'Restored. Opened as the chat on screen.');
});
