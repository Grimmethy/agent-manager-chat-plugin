// Idle bound for a streamed reply. The chat's read loop awaits reader.read() with no
// upper bound, so a connection that goes silent hangs the send (and the input) forever.
// This guard arms a one-shot timer that aborts the request's AbortController when no
// data has arrived for the window. Each chunk re-arms it, so a slow but steady stream
// is never cut off; only a silence longer than the window is. The abort makes the
// pending reader.read() reject, so the existing catch path handles it.

// The longest silence allowed on the chat stream before the request is treated as
// stalled. A judgement call: long enough to ride out a slow model's first token, short
// enough that a dead connection does not block the input for long.
export const STREAM_IDLE_MS = 120000;

// Shown instead of the raw AbortError when the idle window (not the user) ended the request.
export const STREAM_STALL_MESSAGE = 'The reply stalled: nothing arrived for 2 minutes. Try again.';

// Timers are injectable so the logic can be tested without waiting.
export function createIdleGuard(controller, {
  windowMs = STREAM_IDLE_MS,
  setTimer = (fn, ms) => setTimeout(fn, ms),
  clearTimer = (id) => clearTimeout(id),
  stillRunning = null, // asks the server whether the turn runs; a turn that works in silence (a long tool call) is not cut off
} = {}) {
  let timer = null;
  let fired = false;
  // Set by stop(). Once stopped the guard is finished: touch() must not re-arm a timer,
  // or a late chunk after the request ended could abort a completed request.
  let stopped = false;

  function stop() {
    stopped = true;
    if (timer !== null) {
      clearTimer(timer);
      timer = null;
    }
  }

  function giveUp() {
    fired = true;
    controller.abort();
  }

  async function onSilence() {
    timer = null;
    let running = false;
    try { running = stillRunning ? (await stillRunning()) === true : false; } catch (e) { /* no answer: treat the request as stalled */ }
    if (stopped || timer !== null) return; // it ended, or a chunk arrived while asking
    if (running) guard.touch();
    else giveUp();
  }

  const guard = {
    // Re-arm: cancel any pending timer and start a fresh window. Call before the request
    // and after every chunk that arrives. A no-op after stop().
    touch() {
      if (stopped) return;
      stop();
      stopped = false;
      timer = setTimer(() => {
        if (stillRunning) return onSilence();
        timer = null;
        return giveUp();
      }, windowMs);
    },
    // Clear any pending timer. Call on every exit path so no timer outlives the request.
    stop,
    // True once the idle window ended the request.
    get fired() {
      return fired;
    },
  };
  return guard;
}
