// test/cletus-handler.test.js — CommonJS, matches src/cletus/conversation.js.
const test = require('node:test');
const assert = require('node:assert');
const { onOwnerStart, onMemberMessage, decideReply, opening, REASKS } = require('../src/cletus/handler');
const C = require('../src/cletus/conversation');

// In-memory fake deps. No model, no storage, no network.
function fakeDeps({ privacy = () => ({ passed: true }), reply = () => 'model reply' } = {}) {
  const store = new Map();
  const calls = { generateReply: [], saves: 0 };
  const deps = {
    loadConversation: async (id) => (store.has(id) ? structuredClone(store.get(id)) : null),
    saveConversation: async (conv) => {
      calls.saves += 1;
      store.set(conv.threadId, structuredClone(conv));
    },
    checkPrivacy: async (text) => privacy(text),
    generateReply: async (args) => {
      calls.generateReply.push(args);
      return reply(args);
    },
  };
  return { store, calls, deps };
}

const T0 = '2026-12-16T09:00:00.000Z';
const T1 = '2026-12-16T09:05:00.000Z';
const T2 = '2026-12-16T09:10:00.000Z';

test('opening names the member, asks about their day, and says they are appreciated', () => {
  const msg = opening('Dana');
  assert.match(msg, /Dana/);
  assert.match(msg, /day/i);
  assert.match(msg, /appreciat/i);
});

test('owner start saves an active conversation with the opening in history', async () => {
  const { store, deps } = fakeDeps();
  const res = await onOwnerStart({ threadId: 't1', memberName: 'Dana', at: T0 }, deps);
  assert.strictEqual(res.action, 'opened');
  const saved = store.get('t1');
  assert.strictEqual(saved.state, C.STATES.active);
  assert.strictEqual(saved.memberName, 'Dana');
  assert.strictEqual(saved.history.length, 1);
  assert.strictEqual(saved.history[0].from, 'cletus');
  assert.strictEqual(saved.history[0].text, res.message);
});

test('passing member reply calls generateReply once with history including the member text, and saves the reply', async () => {
  const { store, calls, deps } = fakeDeps({ reply: () => 'glad to hear it' });
  await onOwnerStart({ threadId: 't1', memberName: 'Dana', at: T0 }, deps);
  const res = await onMemberMessage({ threadId: 't1', from: 'member', text: 'Pretty good today', at: T1 }, deps);
  assert.strictEqual(res.action, 'replied');
  assert.strictEqual(res.message, 'glad to hear it');
  assert.strictEqual(calls.generateReply.length, 1);
  assert.strictEqual(calls.generateReply[0].memberName, 'Dana');
  const texts = calls.generateReply[0].history.map((h) => h.text);
  assert.ok(texts.includes('Pretty good today'));
  const saved = store.get('t1');
  assert.strictEqual(saved.history[saved.history.length - 1].text, 'glad to hear it');
});

test('failing privacy check marks blocked, does not call generateReply, and returns a re-ask', async () => {
  const { store, calls, deps } = fakeDeps({ privacy: () => ({ passed: false }) });
  await onOwnerStart({ threadId: 't1', memberName: 'Dana', at: T0 }, deps);
  const res = await onMemberMessage({ threadId: 't1', from: 'member', text: 'my address is 1 Main St', at: T1 }, deps);
  assert.strictEqual(res.action, 'blocked');
  assert.ok(REASKS.includes(res.message));
  assert.strictEqual(calls.generateReply.length, 0);
  assert.strictEqual(store.get('t1').state, C.STATES.blocked);
});

test('next passing reply after a block calls generateReply and leaves blocked', async () => {
  const { store, calls, deps } = fakeDeps({
    privacy: (text) => ({ passed: text !== 'bad text' }),
  });
  await onOwnerStart({ threadId: 't1', memberName: 'Dana', at: T0 }, deps);
  const blocked = await onMemberMessage({ threadId: 't1', from: 'member', text: 'bad text', at: T1 }, deps);
  assert.strictEqual(blocked.action, 'blocked');
  const res = await onMemberMessage({ threadId: 't1', from: 'member', text: 'Fine now', at: T2 }, deps);
  assert.strictEqual(res.action, 'replied');
  assert.strictEqual(calls.generateReply.length, 1);
  assert.strictEqual(store.get('t1').state, C.STATES.active);
});

test('re-ask wording changes between consecutive blocks', async () => {
  const { deps } = fakeDeps({ privacy: () => ({ passed: false }) });
  await onOwnerStart({ threadId: 't1', memberName: 'Dana', at: T0 }, deps);
  const a = await onMemberMessage({ threadId: 't1', from: 'member', text: 'x', at: T1 }, deps);
  const b = await onMemberMessage({ threadId: 't1', from: 'member', text: 'y', at: T2 }, deps);
  assert.notStrictEqual(a.message, b.message);
});

test('owner stop word ends the conversation and does not call generateReply', async () => {
  const { store, calls, deps } = fakeDeps();
  await onOwnerStart({ threadId: 't1', memberName: 'Dana', at: T0 }, deps);
  const res = await onMemberMessage({ threadId: 't1', from: 'owner', text: 'stop', at: T1 }, deps);
  assert.strictEqual(res.action, 'stopped');
  assert.strictEqual(store.get('t1').state, C.STATES.stopped);
  assert.strictEqual(calls.generateReply.length, 0);
});

test('member message on a missing conversation is ignored and calls no dep besides load', async () => {
  const { calls, deps } = fakeDeps();
  let privacyCalled = false;
  deps.checkPrivacy = async () => { privacyCalled = true; return { passed: true }; };
  const res = await onMemberMessage({ threadId: 'nope', from: 'member', text: 'hi', at: T1 }, deps);
  assert.strictEqual(res.action, 'ignored');
  assert.strictEqual(privacyCalled, false);
  assert.strictEqual(calls.generateReply.length, 0);
  assert.strictEqual(calls.saves, 0);
});

test('checkPrivacy throwing fails closed to blocked', async () => {
  const { store, calls, deps } = fakeDeps({
    privacy: () => { throw new Error('privacy service down'); },
  });
  await onOwnerStart({ threadId: 't1', memberName: 'Dana', at: T0 }, deps);
  const res = await onMemberMessage({ threadId: 't1', from: 'member', text: 'hello', at: T1 }, deps);
  assert.strictEqual(res.action, 'blocked');
  assert.strictEqual(calls.generateReply.length, 0);
  assert.strictEqual(store.get('t1').state, C.STATES.blocked);
});

test('decideReply: passing text returns generate', () => {
  const conv = C.onOwnerStart(C.createConversation('t1', 'Dana', T0), T0);
  const r = decideReply(conv, 'good day', T1, true);
  assert.strictEqual(r.action, 'generate');
});

test('decideReply: stop word returns stopped', () => {
  const conv = C.onOwnerStart(C.createConversation('t1', 'Dana', T0), T0);
  const r = decideReply(conv, 'stop', T1, true);
  assert.strictEqual(r.action, 'stopped');
  assert.strictEqual(r.conv.state, C.STATES.stopped);
});
