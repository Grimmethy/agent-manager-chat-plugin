// src/cletus/handler.js — Connects owner and member events to conversation.js.
// CommonJS, same style as conversation.js. No timers. No model client import:
// the model is reached only through the injected generateReply dependency.
//
// onOwnerStart(event, deps)
//   event: {threadId, memberName, at}
// onMemberMessage(event, deps)
//   event: {threadId, from: 'owner' | 'member', text, at}
// deps: {
//   generateReply({history, memberName}) -> string,
//   checkPrivacy(text) -> {passed: bool},
//   saveConversation(conv),
//   loadConversation(threadId) -> conv | null,
// }

const C = require('./conversation');

function opening(memberName) {
  return `Hi ${memberName}, how has your day been so far? We really appreciate you.`;
}

const REASKS = Object.freeze([
  'Could you tell me a little more about how your day is going?',
  'How has your day been? Feel free to share in your own words.',
  'I would love to hear how things are going for you today.',
]);

function append(conv, from, text, at) {
  return Object.assign({}, conv, {
    history: [...conv.history, { from, text, at }],
  });
}

// Pure decision: no I/O.
function decideReply(conv, text, at, privacyPassed) {
  const next = C.onMemberReply(conv, text, at, privacyPassed);
  if (next.state === C.STATES.stopped) return { conv: next, action: 'stopped' };
  if (privacyPassed === false) {
    // Length-based index: consecutive re-asks differ because each block adds 2 entries.
    const ask = REASKS[next.history.length % REASKS.length];
    return {
      conv: append(next, 'cletus', ask, at),
      action: 'blocked',
      message: ask,
    };
  }
  return { conv: next, action: 'generate' };
}

async function onOwnerStart(event, deps) {
  const message = opening(event.memberName);
  let conv = C.onOwnerStart(
    C.createConversation(event.threadId, event.memberName, event.at),
    event.at
  );
  conv = append(conv, 'cletus', message, event.at);
  await deps.saveConversation(conv);
  return { action: 'opened', message };
}

async function onMemberMessage(event, deps) {
  if (event.from === 'owner') {
    if (!C.isStopWord(event.text)) {
      return { action: 'ignored', reason: 'owner message is not a stop word' };
    }
    const conv = await deps.loadConversation(event.threadId);
    if (!conv) return { action: 'ignored', reason: 'no conversation' };
    await deps.saveConversation(C.onOwnerStop(conv, event.text, event.at));
    return { action: 'stopped' };
  }

  const conv = await deps.loadConversation(event.threadId);
  if (!conv) return { action: 'ignored', reason: 'no conversation' };

  // A throwing or malformed privacy check fails closed.
  let passed;
  try {
    passed = (await deps.checkPrivacy(event.text)).passed === true;
  } catch (err) {
    passed = false;
  }

  const r = decideReply(conv, event.text, event.at, passed);
  await deps.saveConversation(r.conv);

  if (r.action === 'blocked') return { action: 'blocked', message: r.message };
  if (r.action === 'stopped') return { action: 'ignored', reason: 'conversation stopped' };

  const reply = await deps.generateReply({
    history: r.conv.history,
    memberName: r.conv.memberName,
  });
  await deps.saveConversation(append(r.conv, 'cletus', reply, event.at));
  return { action: 'replied', message: reply };
}

module.exports = {
  onOwnerStart,
  onMemberMessage,
  decideReply,
  opening,
  REASKS,
};
