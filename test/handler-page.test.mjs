import { test } from 'node:test';
import assert from 'node:assert/strict';
import { handlerPageHtml } from '../static/handler-page.js';

// Standard five-character escape, local to the test so it depends on no other module.
const esc = (s) =>
  String(s)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');

test('a <script> in request words renders escaped, never as a tag', () => {
  const html = handlerPageHtml(
    {
      text: 'ok',
      errors: [],
      requests: [{ asker: 'bob', since: '1m', words: '<script>alert(1)</script>' }],
    },
    esc,
  );
  assert.ok(html.includes('&lt;script&gt;alert(1)&lt;/script&gt;'));
  assert.ok(!html.includes('<script'));
});

test('empty requests list shows "No waiting questions" and no request rows', () => {
  const html = handlerPageHtml({ text: 'hi', errors: [], requests: [] }, esc);
  assert.ok(html.includes('No waiting questions'));
  assert.ok(!html.includes('<tbody><tr>'));
});

test('an error containing markup is shown escaped, not as a tag', () => {
  const html = handlerPageHtml({ text: '', errors: ['<b>x</b>'], requests: [] }, esc);
  assert.ok(html.includes('&lt;b&gt;x&lt;/b&gt;'));
  assert.ok(!html.includes('<b>'));
});

test('throws a TypeError when esc is not a function', () => {
  assert.throws(() => handlerPageHtml({ text: 'x' }), TypeError);
});
