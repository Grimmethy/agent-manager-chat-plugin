// Unit tests for toAnswerRowsHtml in static/chat.js -- the helper that turns the
// toAnswer items a Developer holds into block rows: sender, text and age, a text field,
// the answer and pass-up buttons, and the Open link last. static/chat.js is a
// browser script, so we lift the source of the functions out of the file and run them
// in a clean vm context, with heldRowWords taken from question-view.js.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
import { heldRowWords } from '../static/question-view.js';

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
  { heldRowWords },
);

const now = Date.parse('2026-12-26T12:00:00Z');
const item = { who: 'dev-manager', text: 'Is the migration safe?', iso: '2026-12-26T11:50:00Z', questionId: 'q1' };

test('each toAnswer item is a block row: sender, text, age, a field, both buttons, then the Open link', () => {
  const html = toAnswerRowsHtml([item], now, 's1').join('');
  assert.ok(html.includes('class="chat-question-row chat-held-row"'));
  assert.ok(html.includes('data-question-id="q1"'));
  assert.ok(html.includes('data-session-id="s1"'));
  assert.ok(html.includes('your manager'));
  assert.ok(html.includes('10 min ago'));
  assert.ok(html.includes('<input type="text" class="chat-held-field"'));
  assert.ok(html.includes('>Answer as developer</button>'));
  assert.ok(html.includes('>Pass up</button>'));
  const passUpAt = html.indexOf('>Pass up</button>');
  const openAt = html.indexOf('<a class="chat-held-open" href="/api/questions/page" target="_top">Open</a>');
  assert.notEqual(openAt, -1, 'Open link must be present');
  assert.ok(openAt > passUpAt, 'Open link must come after the buttons');
  assert.ok(html.endsWith('Open</a></div>'));
});

test('sender, text and session id containing < or & are escaped, not raw markup', () => {
  const html = toAnswerRowsHtml(
    [{ who: '<img src=x>', text: '<b>x</b> & y', iso: '2026-12-26T11:50:00Z' }],
    now,
    '<s>&',
  ).join('');
  assert.ok(!html.includes('<img'));
  assert.ok(!html.includes('<b>x</b>'));
  assert.ok(html.includes('&lt;b&gt;'));
  assert.ok(html.includes('&amp;'));
  assert.ok(html.includes('data-session-id="&lt;s&gt;&amp;"'));
});

test('a missing, non-array or empty toAnswer renders no rows', () => {
  assert.equal(toAnswerRowsHtml(undefined, now, 's1').length, 0);
  assert.equal(toAnswerRowsHtml('nope', now, 's1').length, 0);
  assert.equal(toAnswerRowsHtml([null, 3], now, 's1').length, 0);
  assert.equal(toAnswerRowsHtml([], now, 's1').length, 0);
});

test('renderQuestions shows the unavailable message and no toAnswer rows when toAnswerUnavailable is true', () => {
  const start = src.indexOf('  renderQuestions(note, toAnswer, toAnswerUnavailable) {');
  assert.notEqual(start, -1, 'renderQuestions must take toAnswer and toAnswerUnavailable');
  const body = src.slice(start, src.indexOf('\n  }\n', start));
  assert.ok(body.includes('if (toAnswerUnavailable === true)'));
  assert.ok(body.includes('else lines.push(...toAnswerRowsHtml(toAnswer, Date.now(), this.sessionId))'));
});

// chat.js:99 -- data-question-id is the questionId when it is a string, otherwise the id when that is a string.
test('a string questionId is the row data-question-id', () => {
  const html = toAnswerRowsHtml([{ ...item, questionId: 'q-1' }], now, 's1').join('');
  assert.ok(html.includes('data-question-id="q-1"'), html);
});

test('with no string questionId, the string id is the row data-question-id and undefined never leaks', () => {
  const { questionId, ...rest } = item;
  const html = toAnswerRowsHtml([{ ...rest, id: 'q-2' }], now, 's1').join('');
  assert.ok(html.includes('data-question-id="q-2"'), html);
  assert.ok(!html.includes('data-question-id="undefined"'), html);
});

test('a non-string questionId falls back to the string id', () => {
  const html = toAnswerRowsHtml([{ ...item, questionId: 7, id: 'q-3' }], now, 's1').join('');
  assert.ok(html.includes('data-question-id="q-3"'), html);
});

// renderQuestions is a class method. Lift it the same way and run it in a vm context, so the toAnswerUnavailable branch is checked by what it renders, not by its source text.
const renderQuestionsSrc = (() => {
  const start = src.indexOf('  renderQuestions(note, toAnswer, toAnswerUnavailable) {');
  assert.notEqual(start, -1, 'renderQuestions must exist');
  return src.slice(start, src.indexOf('\n  }\n', start)) + '\n  }';
})();
const renderQuestions = vm.runInNewContext(
  lift('escapeHtml') + '\n' + lift('toAnswerRowsHtml') + '\n;({\n' + renderQuestionsSrc + '\n}).renderQuestions',
  { heldRowWords, questionRows: () => [] },
);

function renderWith(toAnswer, unavailable, note) {
  const strip = { hidden: true, innerHTML: '' };
  renderQuestions.call({ questionStrip: strip, questions: [], answering: false, sessionId: 's1' }, note, toAnswer, unavailable);
  return strip;
}

test('renderQuestions with toAnswerUnavailable true shows the unavailable message and no held rows', () => {
  const strip = renderWith([item], true, 'down');
  assert.ok(strip.innerHTML.includes('Who holds it could not be read: down'), strip.innerHTML);
  assert.ok(!strip.innerHTML.includes('chat-held-row'), strip.innerHTML);
  assert.equal(strip.hidden, false);
});

test('renderQuestions with toAnswerUnavailable false or absent renders the held rows', () => {
  for (const flag of [false, undefined]) {
    const strip = renderWith([item], flag, undefined);
    assert.ok(strip.innerHTML.includes('class="chat-question-row chat-held-row"'), strip.innerHTML);
    assert.ok(!strip.innerHTML.includes('could not be read'), strip.innerHTML);
  }
});
