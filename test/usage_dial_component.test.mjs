import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import * as dial from '../static/components/usage-dial.js';

const SRC = readFileSync(fileURLToPath(new URL('../static/components/usage-dial.js', import.meta.url)), 'utf8');

test('toFraction handles both scales and clamps', () => {
  assert.equal(dial.toFraction(0.5), 0.5);
  assert.equal(dial.toFraction(50, 'percent'), 0.5);
  assert.equal(dial.toFraction(1.7), 1);
  assert.equal(dial.toFraction(-0.2), 0);
  assert.equal(dial.toFraction(250, 'percent'), 1);
  assert.equal(dial.toFraction(undefined), null);
  assert.equal(dial.toFraction(NaN), null);
});

test('pickColors: base is the smaller use, fill is the closer-to-limit window', () => {
  const fh = { utilization: 0.2 };
  const sd = { utilization: 0.8 };
  assert.deepEqual(dial.pickColors(fh, sd), { base: dial.COLOR_FIVE_HOUR, fill: dial.COLOR_SEVEN_DAY });
  assert.deepEqual(dial.pickColors(sd, fh), { base: dial.COLOR_SEVEN_DAY, fill: dial.COLOR_FIVE_HOUR });
  assert.deepEqual(dial.pickColors({ utilization: 0.9 }, { utilization: 0.1 }), { base: dial.COLOR_SEVEN_DAY, fill: dial.COLOR_FIVE_HOUR });
});

test('formatReset formats a fixed timestamp and handles bad input', () => {
  assert.equal(dial.formatReset('2026-12-20T10:30:45Z'), '2026-12-20 10:30 UTC');
  assert.equal(dial.formatReset(null), '--');
  assert.equal(dial.formatReset('not a date'), '--');
});

test('resolveState covers all four outcomes', () => {
  const win = (u, status = 'allowed') => ({ utilization: u, resetsAt: '2026-12-20T10:30:00Z', status });
  const acct = (a, b) => ({ label: 'x', unifiedWindows: { five_hour: a, seven_day: b } });
  assert.equal(dial.resolveState({ grimmAvailable: false, accounts: [acct(win(0.1), win(0.1))] }), 'grimm-unavailable');
  assert.equal(dial.resolveState(null), 'no-data');
  assert.equal(dial.resolveState({ grimmAvailable: true, accounts: [] }), 'no-data');
  assert.equal(dial.resolveState({ grimmAvailable: true, accounts: [acct(win(1), win(0.2, 'rejected'))] }), 'both-out');
  assert.equal(dial.resolveState({ grimmAvailable: true, accounts: [acct(win(0.3), win(0.4))] }), 'ok');
});

test('renderHtml shows the fixed message for each failure state', () => {
  assert.match(dial.renderHtml(null), /No data/);
  assert.match(dial.renderHtml({ grimmAvailable: false, accounts: [] }), /Grimm unavailable/);
  const out = { label: 'a', unifiedWindows: { five_hour: { utilization: 1 }, seven_day: { utilization: 1 } } };
  assert.match(dial.renderHtml({ grimmAvailable: true, accounts: [out] }), /Both accounts out/);
});

test('renderHtml escapes account labels from the payload', () => {
  const acct = { label: '<b>x</b>', unifiedWindows: { five_hour: { utilization: 0.1 }, seven_day: { utilization: 0.2 } } };
  const html = dial.renderHtml({ grimmAvailable: true, accounts: [acct] });
  assert.ok(!html.includes('<b>x</b>'));
  assert.ok(html.includes('&lt;b&gt;x&lt;/b&gt;'));
});

test('change detection: an identical payload does not re-render', () => {
  let writes = 0;
  const container = { _html: '', set innerHTML(v) { writes++; this._html = v; }, get innerHTML() { return this._html; } };
  const listeners = {};
  const target = {
    addEventListener: (n, fn) => { listeners[n] = fn; },
    removeEventListener: (n) => { delete listeners[n]; },
  };
  const unsubscribe = dial.mountUsageDial(container, target);
  assert.equal(writes, 1); // initial no-data render
  const payload = { grimmAvailable: true, accounts: [{ label: 'a', unifiedWindows: { five_hour: { utilization: 0.4 }, seven_day: { utilization: 0.6 } } }] };
  listeners[dial.EVENT_NAME]({ detail: payload });
  assert.equal(writes, 2);
  listeners[dial.EVENT_NAME]({ detail: JSON.parse(JSON.stringify(payload)) });
  assert.equal(writes, 2);
  unsubscribe();
  assert.equal(listeners[dial.EVENT_NAME], undefined);
});

test('the component has no timers and subscribes to rate_limit_event', () => {
  assert.ok(!/setInterval|setTimeout/.test(SRC));
  assert.ok(SRC.includes("addEventListener(EVENT_NAME") || SRC.includes("addEventListener('rate_limit_event'"));
  assert.ok(SRC.includes("'rate_limit_event'"));
});

test('the top comment marks the utilization scale UNVERIFIED and names the phone app', () => {
  const head = SRC.split('\n').slice(0, 10).join('\n');
  assert.ok(head.includes('UNVERIFIED'));
  assert.ok(head.includes('Claude phone app'));
});
