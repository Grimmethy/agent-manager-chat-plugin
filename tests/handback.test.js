// static/handback.js: pure hand-back logic (2026-12-21). Run: node --test tests/handback.test.js
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import {
  validateReason,
  buildHandback,
  summarizeHandbacks,
  HANDBACK_NOT_SAVED_MS,
} from '../static/handback.js';

const fixed = new Date('2026-12-21T00:00:00.000Z');

test('empty, whitespace-only and tab-only reasons are rejected', () => {
  assert.equal(validateReason(''), false);
  assert.equal(validateReason('   '), false);
  assert.equal(validateReason('\t'), false);
});

test('a reason containing a newline or carriage return is rejected (one line only)', () => {
  assert.equal(validateReason('a\nb'), false);
  assert.equal(validateReason('a\r\nb'), false);
  assert.equal(validateReason('a\rb'), false);
});

test('a one-line reason is accepted, surrounding spaces included; non-strings are rejected', () => {
  assert.equal(validateReason('x'), true);
  assert.equal(validateReason(' x '), true);
  assert.equal(validateReason(null), false);
  assert.equal(validateReason(42), false);
});

test('buildHandback trims the reason it stores', () => {
  assert.equal(buildHandback(' x ', fixed).reason, 'x');
});

test('buildHandback stores the injected time as an ISO timestamp, not the wall clock', () => {
  assert.equal(buildHandback('x', fixed).at, '2026-12-21T00:00:00.000Z');
});

test('buildHandback returns exactly the {reason, at} record shape', () => {
  assert.deepStrictEqual(buildHandback('went back to terminal', fixed), {
    reason: 'went back to terminal',
    at: '2026-12-21T00:00:00.000Z',
  });
});

test('buildHandback throws TypeError for a blank or multi-line reason', () => {
  assert.throws(() => buildHandback('   ', fixed), TypeError);
  assert.throws(() => buildHandback('a\nb', fixed), TypeError);
});

test('summarizeHandbacks of no records is count 0 with no reasons', () => {
  assert.deepStrictEqual(summarizeHandbacks([]), { count: 0, reasons: [] });
});

test('summarizeHandbacks counts three records and keeps their reasons in input order', () => {
  const records = [
    { reason: 'first', at: '2026-12-21T00:00:00.000Z' },
    { reason: 'second', at: '2026-12-21T00:00:01.000Z' },
    { reason: 'third', at: '2026-12-21T00:00:02.000Z' },
  ];
  assert.deepStrictEqual(summarizeHandbacks(records), {
    count: 3,
    reasons: ['first', 'second', 'third'],
  });
});

test('HANDBACK_NOT_SAVED_MS is 5000', () => {
  assert.equal(HANDBACK_NOT_SAVED_MS, 5000);
});

test('static/handback.js has no setInterval or setTimeout', () => {
  const src = readFileSync(fileURLToPath(new URL('../static/handback.js', import.meta.url)), 'utf8');
  assert.doesNotMatch(src, /setInterval|setTimeout/);
});
