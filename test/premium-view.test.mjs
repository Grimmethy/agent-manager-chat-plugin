// The Premium view logic (static/premium-view.js). Pure functions, no browser.
import test from 'node:test';
import assert from 'node:assert/strict';
import { premiumFromResponse, premiumBand, premiumPatchBody, premiumToggleOutcome } from '../static/premium-view.js';

test('premiumFromResponse: on is on, off is off and read, a missing on is off and read', () => {
  assert.deepEqual(premiumFromResponse(200, { on: true }), { read: true, on: true, note: '' });
  assert.deepEqual(premiumFromResponse(200, { on: false }), { read: true, on: false, note: '' });
  assert.deepEqual(premiumFromResponse(200, {}), { read: true, on: false, note: '' });
});

test('premiumFromResponse: a non-boolean on, a null body, 404, 500 and status 0 are not read, with a note', () => {
  for (const r of [premiumFromResponse(200, { on: 'yes' }), premiumFromResponse(200, null), premiumFromResponse(404, null), premiumFromResponse(500, null), premiumFromResponse(0, null)]) {
    assert.equal(r.read, false);
    assert.equal(r.on, false);
    assert.ok(r.note.length > 0);
  }
});

test('premiumFromResponse: a server error string becomes the note', () => {
  assert.equal(premiumFromResponse(404, { error: 'Session not found' }).note, 'Premium state not read: Session not found');
});

test('premiumBand: label is Premium; off offers Turn on, on offers Turn off', () => {
  const off = premiumBand(premiumFromResponse(200, { on: false }), false, '');
  assert.equal(off.label, 'Premium');
  assert.equal(off.on, false);
  assert.equal(off.button.label, 'Turn on');
  const on = premiumBand(premiumFromResponse(200, { on: true }), false, '');
  assert.equal(on.on, true);
  assert.equal(on.button.label, 'Turn off');
});

test('premiumBand: busy disables the button', () => {
  assert.equal(premiumBand(premiumFromResponse(200, {}), true, '').button.disabled, true);
  assert.equal(premiumBand(premiumFromResponse(200, {}), false, '').button.disabled, false);
});

test('premiumBand: an unread view has no button and a non-empty note', () => {
  const b = premiumBand(premiumFromResponse(500, null), false, '');
  assert.equal(b.button, null);
  assert.ok(b.note.length > 0);
});

test('premiumBand: extraNote is appended to the note', () => {
  const b = premiumBand(premiumFromResponse(200, {}), false, 'Premium not changed: nope');
  assert.ok(b.note.endsWith('Premium not changed: nope'));
});

test('premiumBand: on and off colours differ, and both are amber or grey, not red', () => {
  const on = premiumBand(premiumFromResponse(200, { on: true }), false, '').colors;
  const off = premiumBand(premiumFromResponse(200, { on: false }), false, '').colors;
  assert.notEqual(on.text, off.text);
  assert.equal(on.text, '#f5b301');
  assert.equal(on.border, '#b45309');
});

test('premiumPatchBody: off gives on true, on gives on false, unread and null give null', () => {
  assert.deepEqual(premiumPatchBody(premiumFromResponse(200, { on: false })), { on: true });
  assert.deepEqual(premiumPatchBody(premiumFromResponse(200, { on: true })), { on: false });
  assert.equal(premiumPatchBody(premiumFromResponse(500, null)), null);
  assert.equal(premiumPatchBody(null), null);
});

test('premiumToggleOutcome: a 2xx with a boolean on succeeds with the new view', () => {
  const o = premiumToggleOutcome(200, { on: true });
  assert.equal(o.ok, true);
  assert.deepEqual(o.view, { read: true, on: true, note: '' });
});

test('premiumToggleOutcome: a 200 without a boolean is a failure, never read as off', () => {
  const o = premiumToggleOutcome(200, {});
  assert.equal(o.ok, false);
  assert.equal(o.view, null);
});

test('premiumToggleOutcome: a 403 with an error fails and carries that text', () => {
  const o = premiumToggleOutcome(403, { error: 'Premium is not available here.' });
  assert.equal(o.ok, false);
  assert.equal(o.note, 'Premium not changed: Premium is not available here.');
});

test('premiumToggleOutcome: a 500 with a null body fails with the fallback note', () => {
  const o = premiumToggleOutcome(500, null);
  assert.equal(o.ok, false);
  assert.equal(o.note, 'Premium not changed: HTTP 500');
});

test('no lock: an extra locked field does not disable the button', () => {
  const b = premiumBand(premiumFromResponse(200, { on: false, locked: true }), false, '');
  assert.equal(b.button.disabled, false);
});
