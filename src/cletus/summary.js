// src/cletus/summary.js — Pure daily summary of threads needing attention.
// No I/O, no timers, no model calls. The caller passes the thread list in.

import { STATES } from './conversation.js';

const NONE_TEXT = 'No waiting or blocked threads.';

function timeOf(since) {
  if (typeof since !== 'string') return 'unknown';
  const match = since.match(/T(\d{2}:\d{2})/);
  return match ? match[1] : 'unknown';
}

export function generateDailySummary(threads) {
  const list = Array.isArray(threads) ? threads : [];
  const lines = [];
  for (const conv of list) {
    if (!conv || !conv.state) continue;
    if (conv.state !== STATES.waiting && conv.state !== STATES.blocked) continue;
    const name = conv.memberName ?? 'unknown member';
    lines.push(`${name}: ${conv.state} since ${timeOf(conv.since)}`);
  }
  if (lines.length === 0) return NONE_TEXT;
  return lines.join('\n');
}
