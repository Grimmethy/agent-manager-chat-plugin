import test from 'node:test';
import assert from 'node:assert/strict';
import { flagsFromResponse, noticeText, applyFlags, DEFAULT_FLAGS, HIDDEN_CLASS, MINIS_HIDDEN_CLASS, NOTICE_CLASS } from '../static/sidebar-flags.js';

const ok = (flags, warning) => ({ flags, warning: warning === undefined ? null : warning, source: 'saved' });

// A page root with just what applyFlags touches.
function fakeRoot() {
  const classes = new Set(); const kids = [];
  const doc = { createElement: () => ({ className: '', textContent: '', hidden: false }) };
  const root = {
    classList: { toggle: (c, on) => { if (on) classes.add(c); else classes.delete(c); } },
    querySelector: (sel) => kids.find((k) => '.' + k.className === sel) || null,
    appendChild: (k) => kids.push(k),
  };
  return { root, doc, classes, kids };
}

test('a good answer gives the flags exactly, and passes a warning through as the note', () => {
  assert.deepEqual(flagsFromResponse(200, ok({ showAllChats: false, showMinis: true })), { flags: { showAllChats: false, showMinis: true }, note: null });
  assert.equal(flagsFromResponse(200, ok({ showAllChats: true, showMinis: false }, 'the saved layout is not valid; showing the defaults')).note, 'the saved layout is not valid; showing the defaults');
});

test('an answer that cannot be read shows every chat and says why, never hides on a guess', () => {
  for (const [status, body, why] of [[500, null, 'HTTP 500'], [500, ok({ showAllChats: false, showMinis: false }), 'HTTP 500'], [0, null, 'no answer from the chat plugin'], [200, {}, 'HTTP 200'], [200, ok({ showAllChats: 'no', showMinis: true }), 'HTTP 200'], [200, ok({ showAllChats: true }), 'HTTP 200']]) {
    const r = flagsFromResponse(status, body);
    assert.deepEqual(r.flags, DEFAULT_FLAGS);
    assert.match(r.note, /Could not read the show\/hide setting/);
    assert.ok(r.note.includes(why), why);
  }
  assert.notEqual(flagsFromResponse(0, null).flags, DEFAULT_FLAGS);
});

test('noticeText: nothing when all is shown, the hidden line when chats are hidden, the note alone when only a note', () => {
  assert.equal(noticeText({ showAllChats: true, showMinis: true }, null), null);
  assert.equal(noticeText({ showAllChats: true, showMinis: false }, null), null);
  assert.match(noticeText({ showAllChats: false, showMinis: true }, null), /^All chats are hidden\. Use Show chats on the dashboard/);
  assert.equal(noticeText({ showAllChats: true, showMinis: true }, 'x'), 'x');
  assert.equal(noticeText({ showAllChats: false, showMinis: true }, 'x').endsWith(' x'), true);
});

test('applyFlags: hide all sets the class and shows the line; show all clears both', () => {
  const w = fakeRoot();
  applyFlags(w.root, { showAllChats: false, showMinis: true }, null, w.doc);
  assert.ok(w.classes.has(HIDDEN_CLASS)); assert.ok(!w.classes.has(MINIS_HIDDEN_CLASS));
  assert.equal(w.kids.length, 1); assert.equal(w.kids[0].className, NOTICE_CLASS);
  assert.equal(w.kids[0].hidden, false); assert.match(w.kids[0].textContent, /All chats are hidden/);
  applyFlags(w.root, { showAllChats: true, showMinis: true }, null, w.doc);
  assert.ok(!w.classes.has(HIDDEN_CLASS));
  assert.equal(w.kids.length, 1); assert.equal(w.kids[0].hidden, true); assert.equal(w.kids[0].textContent, '');
});

test('applyFlags: minis off sets only the minis class and makes no notice element', () => {
  const w = fakeRoot();
  applyFlags(w.root, { showAllChats: true, showMinis: false }, null, w.doc);
  assert.ok(w.classes.has(MINIS_HIDDEN_CLASS)); assert.ok(!w.classes.has(HIDDEN_CLASS));
  assert.equal(w.kids.length, 0);
});

test('applyFlags: a read error shows its note on a fully shown screen, and the notice element is reused on every apply', () => {
  const w = fakeRoot();
  const r = flagsFromResponse(500, null);
  applyFlags(w.root, r.flags, r.note, w.doc);
  assert.ok(!w.classes.has(HIDDEN_CLASS)); assert.match(w.kids[0].textContent, /HTTP 500/);
  applyFlags(w.root, { showAllChats: false, showMinis: true }, null, w.doc);
  applyFlags(w.root, { showAllChats: false, showMinis: true }, null, w.doc);
  assert.equal(w.kids.length, 1);
});

test('applyFlags with no root does nothing and does not throw', () => {
  assert.doesNotThrow(() => applyFlags(null, DEFAULT_FLAGS, null, null));
});
