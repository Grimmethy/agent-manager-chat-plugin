// test/reviewer-loader.test.js — Tests for src/reviewer-loader.js.
// Run: node --test test/reviewer-loader.test.js
// Uses only fakes: no file, network or real timer access (apart from reading the module source for the timer check).

import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { loadReviewedTask } from '../src/reviewer-loader.js';

const ISO_RE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$/;

function fakeSink() {
  const sink = {
    received: [],
    send(value) {
      sink.received.push(value);
    },
  };
  return sink;
}

test('a task entering review yields loaded and passes the same grounding reference', () => {
  const G = { taskId: 'task-1', items: ['a', 'b'] };
  const accessor = () => G;
  const chatSink = fakeSink();

  const result = loadReviewedTask('task-1', { grounding: accessor, chatSink });

  assert.equal(result.loadStatus, 'loaded');
  assert.equal(result.reason, '');
  assert.match(result.since, ISO_RE);
  assert.equal(chatSink.received.length, 1);
  assert.strictEqual(chatSink.received[0], G);
});

test('an accessor that throws yields not_loaded with a non-empty reason and does not throw', () => {
  const accessor = () => {
    throw new Error('grounding unavailable');
  };
  const chatSink = fakeSink();

  let result;
  assert.doesNotThrow(() => {
    result = loadReviewedTask('task-2', { grounding: accessor, chatSink });
  });

  assert.equal(result.loadStatus, 'not_loaded');
  assert.equal(typeof result.reason, 'string');
  assert.ok(result.reason.length > 0);
  assert.match(result.since, ISO_RE);
  assert.equal(chatSink.received.length, 0);
});

test('a chat sink that throws yields not_loaded with a non-empty reason and does not throw', () => {
  const G = { taskId: 'task-3' };
  const accessor = () => G;
  const chatSink = {
    send() {
      throw new Error('sink down');
    },
  };

  let result;
  assert.doesNotThrow(() => {
    result = loadReviewedTask('task-3', { grounding: accessor, chatSink });
  });

  assert.equal(result.loadStatus, 'not_loaded');
  assert.ok(result.reason.length > 0);
});

test('the returned object has only loadStatus, reason and since', () => {
  const result = loadReviewedTask('task-4', {
    grounding: () => ({ taskId: 'task-4' }),
    chatSink: fakeSink(),
  });
  assert.deepEqual(Object.keys(result).sort(), ['loadStatus', 'reason', 'since']);
});

test('src/reviewer-loader.js contains no timer calls', () => {
  const source = fs.readFileSync(new URL('../src/reviewer-loader.js', import.meta.url), 'utf8');
  assert.doesNotMatch(source, /\bsetInterval\b|\bsetTimeout\b|\bsleep\b/);
});
