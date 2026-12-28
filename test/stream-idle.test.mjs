import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createIdleGuard, STREAM_IDLE_MS, STREAM_STALL_MESSAGE } from '../static/stream-idle.js';

// A fake clock: timers fire only when advance() moves time past their deadline.
function fakeScheduler() {
  let now = 0;
  let nextId = 1;
  const timers = new Map();
  return {
    setTimer(fn, ms) {
      const id = nextId++;
      timers.set(id, { at: now + ms, fn });
      return id;
    },
    clearTimer(id) {
      timers.delete(id);
    },
    advance(ms) {
      now += ms;
      for (const [id, t] of [...timers]) {
        if (timers.has(id) && t.at <= now) {
          timers.delete(id);
          t.fn();
        }
      }
    },
    get pending() {
      return timers.size;
    },
  };
}

// A reader.read() that never produces data and rejects when the signal aborts,
// the way a fetch body reader does.
function stalledRead(signal) {
  return new Promise((_, reject) => {
    signal.addEventListener('abort', () => reject(signal.reason), { once: true });
  });
}

test('a stalled stream is aborted after the idle window and the pending read rejects', async () => {
  const sched = fakeScheduler();
  const controller = new AbortController();
  const idle = createIdleGuard(controller, { windowMs: STREAM_IDLE_MS, setTimer: sched.setTimer, clearTimer: sched.clearTimer });
  idle.touch();
  const read = stalledRead(controller.signal);

  sched.advance(STREAM_IDLE_MS - 1);
  assert.equal(controller.signal.aborted, false, 'not aborted before the window ends');

  sched.advance(1);
  assert.equal(controller.signal.aborted, true, 'aborted once the window ends');
  assert.equal(idle.fired, true);
  await assert.rejects(read, (e) => e.name === 'AbortError');
  idle.stop();
});

test('stop() before the window ends cancels the timer: nothing fires later', () => {
  const sched = fakeScheduler();
  const controller = new AbortController();
  const idle = createIdleGuard(controller, { windowMs: STREAM_IDLE_MS, setTimer: sched.setTimer, clearTimer: sched.clearTimer });
  idle.touch();
  sched.advance(STREAM_IDLE_MS - 1);
  assert.equal(sched.pending, 1, 'timer is armed before stop');
  idle.stop();
  assert.equal(sched.pending, 0, 'stop clears the armed timer');
  sched.advance(STREAM_IDLE_MS * 2);
  assert.equal(controller.signal.aborted, false, 'not aborted after stop');
  assert.equal(idle.fired, false);
});

test('touch() re-arms the window from the latest chunk', () => {
  const sched = fakeScheduler();
  const controller = new AbortController();
  const idle = createIdleGuard(controller, { windowMs: STREAM_IDLE_MS, setTimer: sched.setTimer, clearTimer: sched.clearTimer });
  idle.touch();
  sched.advance(STREAM_IDLE_MS - 1);
  idle.touch();
  sched.advance(STREAM_IDLE_MS - 1);
  assert.equal(controller.signal.aborted, false, 'the second touch restarted the window');
  sched.advance(1);
  assert.equal(controller.signal.aborted, true, 'aborted one full window after the last touch');
  assert.equal(idle.fired, true);
});

test('fired stays true after the abort and stop() keeps it true', () => {
  const sched = fakeScheduler();
  const controller = new AbortController();
  const idle = createIdleGuard(controller, { windowMs: STREAM_IDLE_MS, setTimer: sched.setTimer, clearTimer: sched.clearTimer });
  idle.touch();
  sched.advance(STREAM_IDLE_MS);
  assert.equal(idle.fired, true);
  idle.stop();
  assert.equal(idle.fired, true, 'fired is not reset by stop');
  assert.equal(sched.pending, 0);
});

test('touch() after stop() does not re-arm: no timer, no abort, fired stays false', () => {
  const sched = fakeScheduler();
  const controller = new AbortController();
  const idle = createIdleGuard(controller, { windowMs: STREAM_IDLE_MS, setTimer: sched.setTimer, clearTimer: sched.clearTimer });
  idle.touch();
  idle.stop();
  idle.touch();
  assert.equal(sched.pending, 0, 'touch after stop arms nothing');
  sched.advance(STREAM_IDLE_MS * 2);
  assert.equal(controller.signal.aborted, false, 'a finished request is never aborted');
  assert.equal(idle.fired, false);
});

test('a steady stream that chunks faster than the window is never aborted', async () => {
  const sched = fakeScheduler();
  const controller = new AbortController();
  const idle = createIdleGuard(controller, { windowMs: STREAM_IDLE_MS, setTimer: sched.setTimer, clearTimer: sched.clearTimer });
  idle.touch();
  // One chunk every half window, for several full windows, then the stream closes.
  for (let i = 0; i < 10; i++) {
    sched.advance(STREAM_IDLE_MS / 2);
    idle.touch();
  }
  assert.equal(controller.signal.aborted, false);
  assert.equal(idle.fired, false);
  idle.stop();
  assert.equal(sched.pending, 0);
});

test('no idle timer is pending after a normal close, an error, or an abort', () => {
  const sched = fakeScheduler();

  // Normal close: the loop ends, the finally calls stop().
  const c1 = new AbortController();
  const g1 = createIdleGuard(c1, { windowMs: STREAM_IDLE_MS, setTimer: sched.setTimer, clearTimer: sched.clearTimer });
  g1.touch();
  g1.touch();
  g1.stop();
  assert.equal(sched.pending, 0, 'after normal close');

  // Error: the read throws, the finally still calls stop().
  const c2 = new AbortController();
  const g2 = createIdleGuard(c2, { windowMs: STREAM_IDLE_MS, setTimer: sched.setTimer, clearTimer: sched.clearTimer });
  g2.touch();
  try { throw new Error('network'); } catch (e) { /* caught */ } finally { g2.stop(); }
  assert.equal(sched.pending, 0, 'after error');

  // Stop called twice is harmless.
  g2.stop();
  assert.equal(sched.pending, 0, 'after second stop');
});

test('the stall message is a plain sentence, not a raw AbortError string', () => {
  assert.match(STREAM_STALL_MESSAGE, /stalled/);
  assert.doesNotMatch(STREAM_STALL_MESSAGE, /AbortError|aborted/);
});
