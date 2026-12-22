// Pure hand-back logic (2026-12-21): a user's reason for sending work back to a terminal, and the summary of
// stored reasons. No DOM, no timers, no fetch. The stored record shape is {reason, at} and nothing else.
//
// validateReason(text): true only for a non-blank string on a single line.
// buildHandback(reason, now): throws TypeError for an invalid reason; otherwise returns {reason: trimmed, at: ISO}.
// summarizeHandbacks(records): {count, reasons} in input order.
// HANDBACK_NOT_SAVED_MS: how long the UI waits before reporting that a hand-back was not saved.

export const HANDBACK_NOT_SAVED_MS = 5000;

export function validateReason(text) {
  return typeof text === 'string' && text.trim() !== '' && !/[\r\n]/.test(text);
}

export function buildHandback(reason, now) {
  if (!validateReason(reason)) throw new TypeError('invalid hand-back reason');
  return { reason: reason.trim(), at: now.toISOString() };
}

export function summarizeHandbacks(records) {
  return { count: records.length, reasons: records.map((r) => r.reason) };
}
