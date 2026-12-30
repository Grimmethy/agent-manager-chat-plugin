import { test } from 'node:test';
import assert from 'node:assert/strict';
import { renderRoleCard } from '../static/role-activation-card.js';

const summary = { role: 'reviewer', count: 3, first_activation_timestamp: '2026-01-05T10:00:00Z' };

test('count and since date appear on one line', () => {
  const html = renderRoleCard(summary, 2);
  assert.equal(html.includes('\n'), false);
  assert.match(html, /3 activations since 2026-01-05/);
});

test('missed count is included', () => {
  const html = renderRoleCard(summary, 2);
  assert.match(html, /missed: 2/);
});

test('no inline width above 375px', () => {
  const html = renderRoleCard(summary, 2);
  const widths = [...html.matchAll(/(\d+(?:\.\d+)?)px/g)].map((m) => Number(m[1]));
  assert.ok(widths.length > 0);
  for (const w of widths) assert.ok(w <= 375, `width ${w}px exceeds 375px`);
});

test('missing count shows count unknown', () => {
  const html = renderRoleCard({ role: 'reviewer', count: undefined, first_activation_timestamp: null }, 2);
  assert.match(html, /count unknown/);
  assert.match(html, /since unknown/);
});

test('non-numeric missed count shows missed unknown', () => {
  const html = renderRoleCard(summary, 'many');
  assert.match(html, /missed unknown/);
});

test('role text is HTML-escaped', () => {
  const html = renderRoleCard({ ...summary, role: '<b>x</b>' }, 0);
  assert.equal(html.includes('<b>x</b>'), false);
  assert.match(html, /&lt;b&gt;x&lt;\/b&gt;/);
});
