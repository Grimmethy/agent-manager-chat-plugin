import test from 'node:test';
import assert from 'node:assert/strict';
import { generateDailySummary } from '../src/cletus/summary.js';

const SINCE = '2026-12-16T09:30:00.000Z';

function conv(memberName, state, since = null) {
  return { threadId: `t-${memberName}`, memberName, state, since, history: [] };
}

test('a waiting thread is listed with its name and time', () => {
  const out = generateDailySummary([conv('Ann', 'waiting', SINCE)]);
  assert.match(out, /Ann/);
  assert.match(out, /09:30/);
  assert.match(out, /waiting/);
});

test('a blocked thread is listed with its name and time', () => {
  const out = generateDailySummary([conv('Ben', 'blocked', SINCE)]);
  assert.match(out, /Ben/);
  assert.match(out, /09:30/);
  assert.match(out, /blocked/);
});

test('active, idle and stopped threads are excluded', () => {
  const out = generateDailySummary([
    conv('Cy', 'active'),
    conv('Di', 'idle'),
    conv('Ed', 'stopped'),
  ]);
  assert.strictEqual(out, 'No waiting or blocked threads.');
});

test('an empty list returns the none-text', () => {
  assert.strictEqual(generateDailySummary([]), 'No waiting or blocked threads.');
});

test('a waiting thread with since null renders since unknown', () => {
  const out = generateDailySummary([conv('Fay', 'waiting', null)]);
  assert.match(out, /Fay/);
  assert.match(out, /since unknown/);
});

test('a null entry in the list does not throw', () => {
  const out = generateDailySummary([null, conv('Gus', 'blocked', SINCE)]);
  assert.match(out, /Gus/);
});
