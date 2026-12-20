// The Edits mark and toggle wording (static/edits-view.js). Pure functions, no browser.
import test from 'node:test';
import assert from 'node:assert/strict';
import { editsFromResponse, editsBand, editsPatchBody, editsToggleOutcome, OFF_NOTE } from '../static/edits-view.js';

const OFF = { ok: true, edits: false, policy: { edits: false, mode: 'sandbox', mark: null, note: null } };
const ON = { ok: true, edits: true, policy: { edits: true, mode: 'open', mark: 'red', note: null } };

test('editsFromResponse reads a chat with Edits off: known, off, no mark', () => {
  assert.deepEqual(editsFromResponse(200, OFF), { known: true, on: false, mark: null, note: '' });
});

test('editsFromResponse reads a chat with Edits on: known, on, red mark', () => {
  assert.deepEqual(editsFromResponse(200, ON), { known: true, on: true, mark: 'red', note: '' });
});

test('editsFromResponse keeps the server note (a locked profession, or a sandbox that could not start)', () => {
  const locked = { ok: true, edits: false, policy: { mark: null, note: 'Edits are always off for the shop profession.' } };
  assert.equal(editsFromResponse(200, locked).note, 'Edits are always off for the shop profession.');
});

test('editsFromResponse counts only a 200 with ok and a boolean edits as read, and says why otherwise', () => {
  assert.deepEqual(editsFromResponse(404, { ok: false, error: 'Session not found' }), { known: false, on: false, mark: null, note: 'Edits state not read: Session not found' });
  assert.equal(editsFromResponse(500, null).note, 'Edits state not read: HTTP 500');
  assert.equal(editsFromResponse(0, null).note, 'Edits state not read: no answer from the chat plugin');
  assert.equal(editsFromResponse(200, { ok: true }).known, false, 'a 200 without a boolean edits is not read');
  assert.equal(editsFromResponse(200, { ok: false, edits: true }).known, false, 'a 200 with ok false is not read');
  assert.equal(editsFromResponse(200, 'text').known, false);
});

test('editsBand shows nothing before the first read', () => {
  assert.equal(editsBand(null, false, '').show, false);
});

test('editsBand for Edits on: the label, the red mark and a button that turns it off', () => {
  const b = editsBand(editsFromResponse(200, ON), false, '');
  assert.deepEqual([b.show, b.label, b.mark, b.buttonLabel, b.buttonDisabled], [true, 'Edits on', 'red', 'Turn Edits off', false]);
});

test('editsBand for Edits off: no red mark and a button that turns it on', () => {
  const b = editsBand(editsFromResponse(200, OFF), false, '');
  assert.deepEqual([b.label, b.mark, b.buttonLabel], ['Edits off', null, 'Turn Edits on']);
  assert.equal(b.note, OFF_NOTE, 'off says what it means');
  assert.equal(OFF_NOTE, 'The model can read files, not change them or run commands.');
  assert.equal(editsBand(editsFromResponse(200, ON), false, '').note, '', 'on adds no such note');
});

test('editsBand disables the button while a change is in flight', () => {
  assert.equal(editsBand(editsFromResponse(200, OFF), true, '').buttonDisabled, true);
});

test('editsBand joins the server note and the last refusal, and for an unread state shows the note with no button', () => {
  const view = { known: true, on: false, mark: null, note: 'The sandbox could not start (no bwrap), so this chat stays read-only.' };
  assert.equal(editsBand(view, false, 'Edits not changed: nope').note, OFF_NOTE + ' The sandbox could not start (no bwrap), so this chat stays read-only. Edits not changed: nope');
  const unread = editsBand(editsFromResponse(500, null), false, 'ignored');
  assert.deepEqual([unread.show, unread.label, unread.buttonLabel, unread.buttonDisabled, unread.note], [true, 'Edits unknown', '', true, 'Edits state not read: HTTP 500']);
});

test('editsPatchBody flips the state shown', () => {
  assert.deepEqual(editsPatchBody({ on: false }), { on: true });
  assert.deepEqual(editsPatchBody({ on: true }), { on: false });
});

test('editsToggleOutcome: only a 200 with ok and a boolean edits is a change, with the new view', () => {
  const o = editsToggleOutcome(200, ON);
  assert.equal(o.ok, true);
  assert.deepEqual(o.view, { known: true, on: true, mark: 'red', note: '' });
});

test('editsToggleOutcome: a refusal keeps the old state and shows the server reason', () => {
  const o = editsToggleOutcome(403, { ok: false, error: 'Edits are always off for the shop profession.' });
  assert.deepEqual([o.ok, o.view, o.note], [false, null, 'Edits not changed: Edits are always off for the shop profession.']);
  assert.equal(editsToggleOutcome(200, { ok: false, edits: true }).ok, false, 'a 200 with ok false is not a change');
  assert.equal(editsToggleOutcome(404, { ok: false, error: 'Session not found or no longer active' }).ok, false);
  assert.equal(editsToggleOutcome(500, null).note, 'Edits not changed: HTTP 500');
  assert.equal(editsToggleOutcome(0, null).note, 'Edits not changed: no answer from the chat plugin');
});

test('a status other than 200 is never a read or a change, even when the body looks right', () => {
  assert.equal(editsFromResponse(500, ON).known, false, 'a 500 with an ok body is not read');
  assert.equal(editsFromResponse(409, OFF).known, false);
  assert.equal(editsToggleOutcome(409, ON).ok, false, 'a 409 with an ok body is not a change');
  assert.equal(editsToggleOutcome(500, OFF).note, 'Edits not changed: HTTP 500');
});
