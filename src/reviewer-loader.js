// src/reviewer-loader.js — Loads a reviewed task's grounding into the reviewer chat.
// Pure with respect to its inputs: the caller supplies grounding and chatSink through deps.
// Never throws into the review; failures are returned as a not_loaded status.

const FALLBACK_REASON = 'reviewer load failed';

function deliver(chatSink, grounding) {
  if (chatSink && typeof chatSink.send === 'function') {
    chatSink.send(grounding);
    return;
  }
  if (chatSink && typeof chatSink.render === 'function') {
    chatSink.render(grounding);
    return;
  }
  throw new Error('chatSink has no send or render method');
}

function reasonFrom(err) {
  const message = err && typeof err.message === 'string' ? err.message.trim() : '';
  return message.length > 0 ? message : FALLBACK_REASON;
}

export function loadReviewedTask(taskId, deps) {
  const since = new Date().toISOString();
  try {
    const grounding = deps.grounding();
    deliver(deps.chatSink, grounding);
    return { loadStatus: 'loaded', reason: '', since };
  } catch (err) {
    return { loadStatus: 'not_loaded', reason: reasonFrom(err), since };
  }
}
