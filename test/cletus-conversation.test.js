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

test('isStopWord ignores ordinary replies that merely start with a stop word', () => {
  assert.strictEqual(isStopWord('Ended up being a great day'), false);
  assert.strictEqual(isStopWord('Endless meetings, honestly'), false);
  assert.strictEqual(isStopWord('stopping by later'), false);
  assert.strictEqual(isStopWord('stop please'), false);
});

test('isStopWord accepts bare stop words with case, whitespace and trailing punctuation', () => {
  assert.strictEqual(isStopWord('Stop.'), true);
  assert.strictEqual(isStopWord('  HALT '), true);
  assert.strictEqual(isStopWord('cancel!'), true);
});

test('onMemberReply does not stop the conversation on an ordinary reply starting with a stop word', () => {
  const started = onOwnerStart(createConversation('t1', 'alice', NOW), NOW);
  const replied = onMemberReply(started, 'Ended up being a great day', LATER, true);
  assert.notStrictEqual(replied.state, STATES.stopped);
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
  const stopped = onOwnerStop(started, 'end', LATER);
  assert.strictEqual(stopped.state, STATES.stopped);
  assert.strictEqual(stopped.history.length, 1);
  assert.strictEqual(stopped.history[0].from, 'owner');
  assert.strictEqual(stopped.history[0].text, 'end');
});

test('stop-by-owner: the stop entry is stamped with the injected clock, not wall-clock time', () => {
  const conv = onOwnerStart(createConversation('t1', 'alice', NOW), NOW);
  const stopped = onOwnerStop(conv, 'end', LATER);
  const last = stopped.history[stopped.history.length - 1];
  assert.strictEqual(last.from, 'owner');
  assert.strictEqual(last.at, LATER);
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
  const stopped = onOwnerStop(conv, 'end', LATER);
  const replied = onMemberReply(stopped, 'wait no stop', LATER, true);
  assert.strictEqual(replied.state, STATES.stopped);
});

test('stopped is terminal: onPrivacyBlock after stop keeps state stopped', () => {
  const conv = createConversation('t1', 'alice', NOW);
  const stopped = onOwnerStop(conv, 'end', LATER);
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

test('onOwnerStart on a stopped conversation returns the same object and stays stopped', () => {
  const stopped = onOwnerStop(createConversation('t1', 'alice', NOW), 'end', LATER);
  const result = onOwnerStart(stopped, LATER);
  assert.strictEqual(result, stopped);
  assert.strictEqual(result.state, STATES.stopped);
});

test('onOwnerStop on a stopped conversation returns the same object and adds no history entry', () => {
  const stopped = onOwnerStop(createConversation('t1', 'alice', NOW), 'end', LATER);
  const again = onOwnerStop(stopped, 'quit', LATER);
  assert.strictEqual(again, stopped);
  assert.strictEqual(again.history.length, 1);
});

test('stop word with privacyPassed=false moves to stopped, not blocked, and leaves since null', () => {
  const started = onOwnerStart(createConversation('t1', 'alice', NOW), NOW);
  const replied = onMemberReply(started, 'stop', LATER, false);
  assert.strictEqual(replied.state, STATES.stopped);
  assert.strictEqual(replied.since, null);
  assert.strictEqual(replied.history.length, 1);
});

test('onPrivacyBlock on a non-stopped conversation sets since to nowIso and copies history', () => {
  const started = onOwnerStart(createConversation('t1', 'alice', NOW), NOW);
  const blocked = onPrivacyBlock(started, LATER);
  assert.strictEqual(blocked.state, STATES.blocked);
  assert.strictEqual(blocked.since, LATER);
  assert.notStrictEqual(blocked.history, started.history);
});

test('onPrivacyBlock on a stopped conversation returns the same object with since still null', () => {
  const stopped = onOwnerStop(createConversation('t1', 'alice', NOW), 'end', LATER);
  const result = onPrivacyBlock(stopped, LATER);
  assert.strictEqual(result, stopped);
  assert.strictEqual(result.since, null);
});

test('waiting -> active on member reply clears a non-null since', () => {
  const waiting = Object.assign({}, createConversation('t1', 'alice', NOW), {
    state: STATES.waiting,
    since: NOW,
  });
  const active = onMemberReply(waiting, 'back', LATER, true);
  assert.strictEqual(active.state, STATES.active);
  assert.strictEqual(active.since, null);
});

test('blocked -> active on a privacy-passing reply clears since', () => {
  const started = onOwnerStart(createConversation('t1', 'alice', NOW), NOW);
  const blocked = onMemberReply(started, 'sensitive', NOW, false);
  assert.strictEqual(blocked.since, NOW);
  const active = onMemberReply(blocked, 'ok now', LATER, true);
  assert.strictEqual(active.state, STATES.active);
  assert.strictEqual(active.since, null);
});

test('isStopWord matches only whole messages, case-insensitively and ignoring surrounding whitespace', () => {
  assert.strictEqual(isStopWord('ending'), false);
  assert.strictEqual(isStopWord('  QUIT  '), true);
  assert.strictEqual(isStopWord('Stopping'), false);
  assert.strictEqual(isStopWord('the end'), false);
});

test('isStopWord returns false for non-string input', () => {
  assert.strictEqual(isStopWord(null), false);
  assert.strictEqual(isStopWord(undefined), false);
  assert.strictEqual(isStopWord(42), false);
  assert.strictEqual(isStopWord(['stop']), false);
});

test('isStopWord accepts every STOP_WORDS entry followed by any run of trailing punctuation', () => {
  for (const word of STOP_WORDS) {
    for (const tail of ['', '.', '!', '?', ',', ';', ':', '!!', '?;']) {
      assert.strictEqual(isStopWord(word + tail), true, `${word}${tail}`);
    }
  }
});

test('isStopWord rejects a stop word with more text attached after it', () => {
  assert.strictEqual(isStopWord('stop.x'), false);
  assert.strictEqual(isStopWord('stop now'), false);
});

test('onMemberReply with privacyPassed=false on an ordinary reply blocks with since and records the member entry', () => {
  const started = onOwnerStart(createConversation('t1', 'alice', NOW), NOW);
  const blocked = onMemberReply(started, 'my salary is high', LATER, false);
  assert.strictEqual(blocked.state, STATES.blocked);
  assert.strictEqual(blocked.since, LATER);
  assert.strictEqual(blocked.history.length, 1);
  assert.strictEqual(blocked.history[0].from, 'member');
  assert.strictEqual(blocked.history[0].at, LATER);
});

test('onMemberReply with privacyPassed left undefined does not block', () => {
  const started = onOwnerStart(createConversation('t1', 'alice', NOW), NOW);
  const replied = onMemberReply(started, 'hi', LATER);
  assert.strictEqual(replied.state, STATES.active);
  assert.strictEqual(replied.since, null);
});

test('every transition entry point returns the same object once stopped', () => {
  const stopped = onOwnerStop(createConversation('t1', 'alice', NOW), 'end', LATER);
  assert.strictEqual(onMemberReply(stopped, 'hi', LATER, false), stopped);
  assert.strictEqual(onMemberReply(stopped, 'hi', LATER, true), stopped);
  assert.strictEqual(onOwnerStart(stopped, LATER), stopped);
  assert.strictEqual(onOwnerStop(stopped, 'end', LATER), stopped);
  assert.strictEqual(onPrivacyBlock(stopped, LATER), stopped);
});

test('onPrivacyBlock leaves the input conversation unchanged', () => {
  const started = onOwnerStart(createConversation('t1', 'alice', NOW), NOW);
  const before = started.history.length;
  onPrivacyBlock(started, LATER);
  assert.strictEqual(started.state, STATES.active);
  assert.strictEqual(started.since, null);
  assert.strictEqual(started.history.length, before);
});

test('STATES and STOP_WORDS are frozen', () => {
  assert.ok(Object.isFrozen(STATES));
  assert.ok(Object.isFrozen(STOP_WORDS));
});
