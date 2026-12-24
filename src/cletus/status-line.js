// src/cletus/status-line.js — Pure one-line status text for a thread.
// No I/O, no timers, no model calls. The caller passes the conversation in.

import { STATES } from './conversation.js';

const BLOCKED_TEXT = 'Blocked by privacy check, asks again on next reply';

function timeOf(since) {
  if (typeof since !== 'string') return 'unknown';
  const match = since.match(/T(\d{2}:\d{2})/);
  return match ? match[1] : 'unknown';
}

export function renderCletusStatus(conv) {
  if (!conv || !conv.state) return '';
  if (conv.state === STATES.waiting) {
    return `Waiting on member since ${timeOf(conv.since)}`;
  }
  if (conv.state === STATES.blocked) {
    return BLOCKED_TEXT;
  }
  return '';
}
