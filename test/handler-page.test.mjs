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

test('a <script> in waiting words renders escaped, never as a tag', () => {
  const html = handlerPageHtml(
    {
      page: 'ok',
      errors: [],
      waiting: [{ id: 'q1', asker: 'bob', asker_id: 'u1', since: '1m', words: '<script>alert(1)</script>' }],
    },
    esc,
  );
  assert.ok(html.includes('&lt;script&gt;alert(1)&lt;/script&gt;'));
  assert.ok(!html.includes('<script'));
});

test('empty waiting list shows "No waiting questions" and no request rows', () => {
  const html = handlerPageHtml({ page: 'hi', errors: [], waiting: [] }, esc);
  assert.ok(html.includes('No waiting questions'));
  assert.ok(!html.includes('<tbody><tr>'));
});

test('an error containing markup is shown escaped, not as a tag', () => {
  const html = handlerPageHtml({ page: '', errors: ['<b>x</b>'], waiting: [] }, esc);
  assert.ok(html.includes('&lt;b&gt;x&lt;/b&gt;'));
  assert.ok(!html.includes('<b>'));
});

test('throws a TypeError when esc is not a function', () => {
  assert.throws(() => handlerPageHtml({ page: 'x' }), TypeError);
});

test('exact handler_page() shape: persona text and each waiting row show', () => {
  const shape = {
    page: 'I am the handler persona text',
    errors: [],
    waiting: [
      { id: 'q1', asker: 'alice', asker_id: 'u1', words: 'can we meet tomorrow', since: '5m' },
      { id: 'q2', asker: 'bob', asker_id: 'u2', words: 'status on the order', since: '12m' },
    ],
  };
  const html = handlerPageHtml(shape, esc);
  assert.ok(html.includes('I am the handler persona text'));
  assert.ok(html.includes('can we meet tomorrow'));
  assert.ok(html.includes('status on the order'));
  assert.ok(html.includes('alice'));
  assert.ok(!html.includes('No waiting questions'));
});
