// src/cletus/conversation.js — Pure conversation state machine.
// No I/O, no timers, no model calls.

const STATES = Object.freeze({
  idle: 'idle',
  active: 'active',
  waiting: 'waiting',
  blocked: 'blocked',
  stopped: 'stopped',
});

const STOP_WORDS = Object.freeze(['stop', 'end', 'quit', 'cancel', 'halt']);

function isStopWord(text) {
  if (typeof text !== 'string') return false;
  const trimmed = text.trim().toLowerCase();
  const firstWord = trimmed.match(/^\p{L}+/u);
  if (!firstWord) return false;
  return STOP_WORDS.includes(firstWord[0]);
}

function createConversation(threadId, memberName, nowIso) {
  return {
    threadId,
    memberName,
    state: STATES.idle,
    since: null,
    history: [],
  };
}

function onOwnerStart(conv, nowIso) {
  if (conv.state === STATES.stopped) return conv;
  return Object.assign({}, conv, {
    state: STATES.active,
    since: null,
    history: [...conv.history],
  });
}

function onMemberReply(conv, text, nowIso, privacyPassed) {
  if (conv.state === STATES.stopped) return conv;
  const history = [...conv.history, { from: 'member', text, at: nowIso }];
  if (isStopWord(text)) {
    return Object.assign({}, conv, { state: STATES.stopped, history });
  }
  if (privacyPassed === false) {
    return Object.assign({}, conv, {
      state: STATES.blocked,
      since: nowIso,
      history,
    });
  }
  if (conv.state === STATES.active) {
    return Object.assign({}, conv, { history });
  }
  // From idle/waiting/blocked: transition to active on reply if privacy passes
  return Object.assign({}, conv, {
    state: STATES.active,
    since: null,
    history,
  });
}

function onOwnerStop(conv, word) {
  if (conv.state === STATES.stopped) return conv;
  const history = [...conv.history, { from: 'owner', text: word, at: Date.now() }];
  return Object.assign({}, conv, { state: STATES.stopped, history });
}

function onPrivacyBlock(conv, nowIso) {
  if (conv.state === STATES.stopped) return conv;
  return Object.assign({}, conv, {
    state: STATES.blocked,
    since: nowIso,
    history: [...conv.history],
  });
}

module.exports = {
  STATES,
  STOP_WORDS,
  isStopWord,
  createConversation,
  onOwnerStart,
  onMemberReply,
  onOwnerStop,
  onPrivacyBlock,
};
