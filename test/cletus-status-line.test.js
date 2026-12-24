import test from 'node:test';
import assert from 'node:assert/strict';
import { renderCletusStatus } from '../src/cletus/status-line.js';

const SINCE = '2026-12-16T16:27:23.546Z';

test('waiting with valid since returns formatted line', () => {
  const conv = { threadId: 't1', memberName: 'M', state: 'waiting', since: SINCE, history: [] };
  assert.strictEqual(renderCletusStatus(conv), 'Waiting on member since 16:27');
});

test('waiting with null since renders unknown', () => {
  const conv = { threadId: 't1', memberName: 'M', state: 'waiting', since: null, history: [] };
  assert.strictEqual(renderCletusStatus(conv), 'Waiting on member since unknown');
});

test('waiting with non-ISO since renders unknown', () => {
  const conv = { threadId: 't1', memberName: 'M', state: 'waiting', since: 'yesterday', history: [] };
  assert.strictEqual(renderCletusStatus(conv), 'Waiting on member since unknown');
});

test('blocked returns the exact privacy line', () => {
  const conv = { threadId: 't1', memberName: 'M', state: 'blocked', since: SINCE, history: [] };
  assert.strictEqual(
    renderCletusStatus(conv),
    'Blocked by privacy check, asks again on next reply',
  );
});

test('idle, active and stopped return empty string', () => {
  for (const state of ['idle', 'active', 'stopped']) {
    const conv = { threadId: 't1', memberName: 'M', state, since: SINCE, history: [] };
    assert.strictEqual(renderCletusStatus(conv), '');
  }
});

test('null conv returns empty string', () => {
  assert.strictEqual(renderCletusStatus(null), '');
  assert.strictEqual(renderCletusStatus(undefined), '');
});

test('output never contains a newline', () => {
  for (const state of ['waiting', 'blocked', 'idle']) {
    const conv = { threadId: 't1', memberName: 'M', state, since: SINCE, history: [] };
    assert.ok(!renderCletusStatus(conv).includes('\n'));
  }
});
