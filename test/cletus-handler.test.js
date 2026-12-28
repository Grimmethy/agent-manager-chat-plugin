// test/cletus-handler.test.js — CommonJS, matches src/cletus/conversation.js.
const test = require('node:test');
const assert = require('node:assert/strict');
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
  assert.equal(res.action, 'opened');
  const saved = store.get('t1');
  assert.equal(saved.state, C.STATES.active);
  assert.equal(saved.memberName, 'Dana');
  assert.equal(saved.history.length, 1);
  assert.equal(saved.history[0].from, 'cletus');
  assert.equal(saved.history[0].text, res.message);
  assert.equal(saved.history[0].at, T0);
});

test('passing member reply calls generateReply once with history including the member text, and saves the reply', async () => {
  const { store, calls, deps } = fakeDeps({ reply: () => 'glad to hear it' });
  await onOwnerStart({ threadId: 't1', memberName: 'Dana', at: T0 }, deps);
  const res = await onMemberMessage({ threadId: 't1', from: 'member', text: 'Pretty good today', at: T1 }, deps);
  assert.equal(res.action, 'replied');
  assert.equal(res.message, 'glad to hear it');
  assert.equal(calls.generateReply.length, 1);
  assert.equal(calls.generateReply[0].memberName, 'Dana');
  const texts = calls.generateReply[0].history.map((h) => h.text);
  assert.ok(texts.includes('Pretty good today'));
  const saved = store.get('t1');
  const last = saved.history[saved.history.length - 1];
  assert.equal(last.text, 'glad to hear it');
  assert.equal(last.from, 'cletus');
  assert.equal(last.at, T1);
});

test('failing privacy check marks blocked, does not call generateReply, and returns a re-ask', async () => {
  const { store, calls, deps } = fakeDeps({ privacy: () => ({ passed: false }) });
  await onOwnerStart({ threadId: 't1', memberName: 'Dana', at: T0 }, deps);
  const res = await onMemberMessage({ threadId: 't1', from: 'member', text: 'my address is 1 Main St', at: T1 }, deps);
  assert.equal(res.action, 'blocked');
  assert.ok(REASKS.includes(res.message));
  assert.equal(calls.generateReply.length, 0);
  assert.equal(store.get('t1').state, C.STATES.blocked);
});

test('next passing reply after a block calls generateReply and leaves blocked', async () => {
  const { store, calls, deps } = fakeDeps({
    privacy: (text) => ({ passed: text !== 'bad text' }),
  });
  await onOwnerStart({ threadId: 't1', memberName: 'Dana', at: T0 }, deps);
  const blocked = await onMemberMessage({ threadId: 't1', from: 'member', text: 'bad text', at: T1 }, deps);
  assert.equal(blocked.action, 'blocked');
  const res = await onMemberMessage({ threadId: 't1', from: 'member', text: 'Fine now', at: T2 }, deps);
  assert.equal(res.action, 'replied');
  assert.equal(calls.generateReply.length, 1);
  assert.equal(store.get('t1').state, C.STATES.active);
});

test('re-ask wording changes between consecutive blocks, and both come from REASKS', async () => {
  const { deps } = fakeDeps({ privacy: () => ({ passed: false }) });
  await onOwnerStart({ threadId: 't1', memberName: 'Dana', at: T0 }, deps);
  const a = await onMemberMessage({ threadId: 't1', from: 'member', text: 'x', at: T1 }, deps);
  const b = await onMemberMessage({ threadId: 't1', from: 'member', text: 'y', at: T2 }, deps);
  assert.notEqual(a.message, b.message);
  assert.ok(REASKS.includes(a.message));
  assert.ok(REASKS.includes(b.message));
});

test('decideReply: consecutive failed-privacy re-asks differ and are both in REASKS', () => {
  const conv = C.onOwnerStart(C.createConversation('t1', 'Dana', T0), T0);
  const r1 = decideReply(conv, 'a', T1, false);
  const r2 = decideReply(r1.conv, 'b', T2, false);
  assert.equal(r1.action, 'blocked');
  assert.equal(r2.action, 'blocked');
  assert.notEqual(r1.message, r2.message);
  assert.ok(REASKS.includes(r1.message));
  assert.ok(REASKS.includes(r2.message));
});

test('owner stop word ends the conversation, stamps the stop time, and does not call generateReply', async () => {
  const { store, calls, deps } = fakeDeps();
  await onOwnerStart({ threadId: 't1', memberName: 'Dana', at: T0 }, deps);
  const res = await onMemberMessage({ threadId: 't1', from: 'owner', text: 'stop', at: T2 }, deps);
  assert.equal(res.action, 'stopped');
  const saved = store.get('t1');
  assert.equal(saved.state, C.STATES.stopped);
  const last = saved.history[saved.history.length - 1];
  assert.equal(last.from, 'owner');
  assert.equal(last.text, 'stop');
  assert.equal(last.at, T2);
  assert.equal(calls.generateReply.length, 0);
});

test('owner message that is not a stop word is ignored and changes nothing', async () => {
  const { store, calls, deps } = fakeDeps();
  await onOwnerStart({ threadId: 't1', memberName: 'Dana', at: T0 }, deps);
  const before = structuredClone(store.get('t1'));
  const savesBefore = calls.saves;
  const res = await onMemberMessage({ threadId: 't1', from: 'owner', text: 'how is it going', at: T1 }, deps);
  assert.equal(res.action, 'ignored');
  assert.equal(calls.saves, savesBefore);
  assert.deepEqual(store.get('t1'), before);
  assert.equal(calls.generateReply.length, 0);
});

test('owner stop word with no saved conversation is ignored with reason no conversation', async () => {
  const { calls, deps } = fakeDeps();
  const res = await onMemberMessage({ threadId: 'nope', from: 'owner', text: 'stop', at: T1 }, deps);
  assert.equal(res.action, 'ignored');
  assert.equal(res.reason, 'no conversation');
  assert.equal(calls.saves, 0);
});

test('member message on a missing conversation is ignored and calls no dep besides load', async () => {
  const { calls, deps } = fakeDeps();
  let privacyCalled = false;
  deps.checkPrivacy = async () => { privacyCalled = true; return { passed: true }; };
  const res = await onMemberMessage({ threadId: 'nope', from: 'member', text: 'hi', at: T1 }, deps);
  assert.equal(res.action, 'ignored');
  assert.equal(privacyCalled, false);
  assert.equal(calls.generateReply.length, 0);
  assert.equal(calls.saves, 0);
});

test('checkPrivacy throwing fails closed to blocked', async () => {
  const { store, calls, deps } = fakeDeps({
    privacy: () => { throw new Error('privacy service down'); },
  });
  await onOwnerStart({ threadId: 't1', memberName: 'Dana', at: T0 }, deps);
  const res = await onMemberMessage({ threadId: 't1', from: 'member', text: 'hello', at: T1 }, deps);
  assert.equal(res.action, 'blocked');
  assert.ok(REASKS.includes(res.message));
  assert.equal(calls.generateReply.length, 0);
  assert.equal(store.get('t1').state, C.STATES.blocked);
});

test('a non-true passed value from checkPrivacy fails closed to blocked', async () => {
  const results = [{ passed: 'yes' }, { passed: 1 }, {}, undefined];
  for (const result of results) {
    const { calls, deps } = fakeDeps({ privacy: () => result });
    await onOwnerStart({ threadId: 't1', memberName: 'Dana', at: T0 }, deps);
    const res = await onMemberMessage({ threadId: 't1', from: 'member', text: 'hello', at: T1 }, deps);
    assert.equal(res.action, 'blocked', `result ${JSON.stringify(result)}`);
    assert.equal(calls.generateReply.length, 0, `result ${JSON.stringify(result)}`);
  }
});

test('decideReply: passing text returns generate', () => {
  const conv = C.onOwnerStart(C.createConversation('t1', 'Dana', T0), T0);
  const r = decideReply(conv, 'good day', T1, true);
  assert.equal(r.action, 'generate');
});

test('decideReply: stop word returns stopped', () => {
  const conv = C.onOwnerStart(C.createConversation('t1', 'Dana', T0), T0);
  const r = decideReply(conv, 'stop', T1, true);
  assert.equal(r.action, 'stopped');
  assert.equal(r.conv.state, C.STATES.stopped);
});
