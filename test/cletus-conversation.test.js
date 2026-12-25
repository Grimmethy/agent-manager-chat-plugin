import test from 'node:test';
import assert from 'node:assert/strict';
import {
  STATES,
  STOP_WORDS,
  isStopWord,
  createConversation,
  onOwnerStart,
  onMemberReply,
  onOwnerStop,
  onPrivacyBlock,
} from '../src/cletus/conversation.js';

const NOW = '2026-12-16T10:00:00.000Z';
const LATER = '2026-12-16T10:05:00.000Z';

test('STATES contains all five states', () => {
  assert.deepStrictEqual(
    Object.keys(STATES).sort(),
    ['active', 'blocked', 'idle', 'stopped', 'waiting'],
  );
});

test('STOP_WORDS is a non-empty array', () => {
  assert.ok(Array.isArray(STOP_WORDS));
  assert.ok(STOP_WORDS.length > 0);
});

test('isStopWord returns true for a matching stop word', () => {
  assert.strictEqual(isStopWord('stop'), true);
});

test('isStopWord is case-insensitive', () => {
  assert.strictEqual(isStopWord('STOP'), true);
  assert.strictEqual(isStopWord('Quit'), true);
});

test('isStopWord returns false for non-matching text', () => {
  assert.strictEqual(isStopWord('hello'), false);
  assert.strictEqual(isStopWord(''), false);
});

test('isStopWord matches a stop word followed by punctuation or more words', () => {
  assert.strictEqual(isStopWord('End!'), true);
  assert.strictEqual(isStopWord('stop please'), true);
});

test('isStopWord does not match a stop word that is only a prefix of the first word', () => {
  assert.strictEqual(isStopWord('Ended up having a great day'), false);
  assert.strictEqual(isStopWord('endorse'), false);
  assert.strictEqual(isStopWord('halting'), false);
  assert.strictEqual(isStopWord('stops'), false);
  assert.strictEqual(isStopWord('stopping'), false);
  assert.strictEqual(isStopWord('ending'), false);
});

test('isStopWord returns false for non-string, empty, and whitespace-only input', () => {
  assert.strictEqual(isStopWord(null), false);
  assert.strictEqual(isStopWord(undefined), false);
  assert.strictEqual(isStopWord(42), false);
  assert.strictEqual(isStopWord('   '), false);
});

test('onMemberReply keeps the conversation active after a prefix-only reply', () => {
  const started = onOwnerStart(createConversation('t1', 'alice', NOW), NOW);
  const replied = onMemberReply(started, 'Ended up having a great day', LATER, true);
  assert.strictEqual(replied.state, STATES.active);
});

test('createConversation returns idle with empty history', () => {
  const conv = createConversation('t1', 'alice', NOW);
  assert.strictEqual(conv.threadId, 't1');
  assert.strictEqual(conv.memberName, 'alice');
  assert.strictEqual(conv.state, STATES.idle);
  assert.strictEqual(conv.since, null);
  assert.deepStrictEqual(conv.history, []);
});

test('stop-by-member: a stop word from the member moves state to stopped', () => {
  const conv = createConversation('t1', 'alice', NOW);
  const started = onOwnerStart(conv, NOW);
  const replied = onMemberReply(started, 'stop', LATER, true);
  assert.strictEqual(replied.state, STATES.stopped);
  assert.strictEqual(replied.history.length, 1);
  assert.strictEqual(replied.history[0].from, 'member');
  assert.strictEqual(replied.history[0].text, 'stop');
});

test('stop-by-owner: one word from the owner moves state to stopped', () => {
  const conv = createConversation('t1', 'alice', NOW);
  const started = onOwnerStart(conv, NOW);
  const stopped = onOwnerStop(started, 'end');
  assert.strictEqual(stopped.state, STATES.stopped);
  assert.strictEqual(stopped.history.length, 1);
  assert.strictEqual(stopped.history[0].from, 'owner');
  assert.strictEqual(stopped.history[0].text, 'end');
});

test('silence: conversation stays active after a normal member reply (no transition to waiting from this module)', () => {
  const conv = createConversation('t1', 'alice', NOW);
  const started = onOwnerStart(conv, NOW);
  const replied = onMemberReply(started, 'hi there', LATER, true);
  assert.strictEqual(replied.state, STATES.active);
  assert.strictEqual(replied.since, null);
});

test('silence: a conversation created idle and never started remains idle', () => {
  const conv = createConversation('t1', 'alice', NOW);
  assert.strictEqual(conv.state, STATES.idle);
  assert.strictEqual(conv.since, null);
});

test('privacy failure: onMemberReply with privacyPassed=false moves to blocked and sets since', () => {
  const conv = createConversation('t1', 'alice', NOW);
  const started = onOwnerStart(conv, NOW);
  const blocked = onMemberReply(started, 'sensitive info', LATER, false);
  assert.strictEqual(blocked.state, STATES.blocked);
  assert.strictEqual(blocked.since, LATER);
  assert.strictEqual(blocked.history.length, 1);
  assert.strictEqual(blocked.history[0].text, 'sensitive info');
});

test('privacy failure: explicit onPrivacyBlock moves to blocked with since', () => {
  const conv = createConversation('t1', 'alice', NOW);
  const started = onOwnerStart(conv, NOW);
  const blocked = onPrivacyBlock(started, LATER);
  assert.strictEqual(blocked.state, STATES.blocked);
  assert.strictEqual(blocked.since, LATER);
});

test('history is a fresh array on every transition (no shared references)', () => {
  const conv = createConversation('t1', 'alice', NOW);
  const started = onOwnerStart(conv, NOW);
  const replied = onMemberReply(started, 'hi', LATER, true);
  assert.notStrictEqual(replied.history, started.history);
});

test('stopped is terminal: member reply after stop keeps state stopped', () => {
  const conv = createConversation('t1', 'alice', NOW);
  const stopped = onOwnerStop(conv, 'end');
  const replied = onMemberReply(stopped, 'wait no stop', LATER, true);
  assert.strictEqual(replied.state, STATES.stopped);
});

test('stopped is terminal: onPrivacyBlock after stop keeps state stopped', () => {
  const conv = createConversation('t1', 'alice', NOW);
  const stopped = onOwnerStop(conv, 'end');
  const blocked = onPrivacyBlock(stopped, LATER);
  assert.strictEqual(blocked.state, STATES.stopped);
});

test('waiting -> active transition on member reply with privacy passing', () => {
  const conv = createConversation('t1', 'alice', NOW);
  const blocked = onPrivacyBlock(conv, NOW);
  const active = onMemberReply(blocked, 'sorry', LATER, true);
  assert.strictEqual(active.state, STATES.active);
  assert.strictEqual(active.since, null);
});

test('idle -> active on member reply when owner has not started yet', () => {
  const conv = createConversation('t1', 'alice', NOW);
  const active = onMemberReply(conv, 'hey', LATER, true);
  assert.strictEqual(active.state, STATES.active);
});
