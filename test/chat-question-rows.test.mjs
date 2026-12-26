// Unit tests for toAnswerRowsHtml in static/chat.js -- the helper that turns the
// toAnswer items a Developer holds into chat-question-row links. static/chat.js is a
// browser script, so we lift the source of the functions out of the file and run them
// in a clean vm context, with answerWords taken from question-view.js.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
import { answerWords } from '../static/question-view.js';

const src = readFileSync(new URL('../static/chat.js', import.meta.url), 'utf8');

function lift(name) {
  const start = src.indexOf('function ' + name + '(');
  assert.notEqual(start, -1, name + ' must be defined in static/chat.js');
  const braceStart = src.indexOf('{', start);
  let depth = 0;
  for (let j = braceStart; j < src.length; j++) {
    if (src[j] === '{') depth++;
    else if (src[j] === '}') {
      depth--;
      if (depth === 0) return src.slice(start, j + 1);
    }
  }
  assert.fail(name + ' body must close');
}

const toAnswerRowsHtml = vm.runInNewContext(
  lift('escapeHtml') + '\n' + lift('toAnswerRowsHtml') + '\n;toAnswerRowsHtml',
  { answerWords },
);

const now = Date.parse('2026-12-26T12:00:00Z');
const item = { who: 'dev-manager', text: 'Is the migration safe?', iso: '2026-12-26T11:50:00Z' };

test('each toAnswer item is a chat-question-row link to the question page in the top window', () => {
  const html = toAnswerRowsHtml([item], now).join('');
  assert.ok(html.includes('class="chat-question-row"'));
  assert.ok(html.includes('href="/api/questions/page"'));
  assert.ok(html.includes('target="_top"'));
  assert.ok(html.includes('your manager'));
  assert.ok(html.includes('10 min ago'));
});

test('sender and text containing < or & are escaped, not raw markup', () => {
  const html = toAnswerRowsHtml(
    [{ who: '<img src=x>', text: '<b>x</b> & y', iso: '2026-12-26T11:50:00Z' }],
    now,
  ).join('');
  assert.ok(!html.includes('<img'));
  assert.ok(!html.includes('<b>x</b>'));
  assert.ok(html.includes('&lt;b&gt;'));
  assert.ok(html.includes('&amp;'));
});

test('rows carry no answer or pass-up control', () => {
  const html = toAnswerRowsHtml([item], now).join('');
  assert.ok(!/<button|<input|<textarea|<form/.test(html));
  assert.ok(!/answer|pass-?up/i.test(html));
});

test('a missing or non-array toAnswer renders no rows', () => {
  assert.equal(toAnswerRowsHtml(undefined, now).length, 0);
  assert.equal(toAnswerRowsHtml('nope', now).length, 0);
  assert.equal(toAnswerRowsHtml([null, 3], now).length, 0);
});

test('renderQuestions shows the unavailable message and no toAnswer rows when toAnswerUnavailable is true', () => {
  const start = src.indexOf('  renderQuestions(note, toAnswer, toAnswerUnavailable) {');
  assert.notEqual(start, -1, 'renderQuestions must take toAnswer and toAnswerUnavailable');
  const body = src.slice(start, src.indexOf('\n  }\n', start));
  assert.ok(body.includes('if (toAnswerUnavailable === true)'));
  assert.ok(body.includes('else lines.push(...toAnswerRowsHtml(toAnswer, Date.now()))'));
});
