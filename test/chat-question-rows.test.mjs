// Unit tests for toAnswerRowsHtml and the held-row methods in static/chat.js -- the helper that turns the
// toAnswer items a Developer holds into block rows: sender, text and age, a text field,
// the answer and pass-up buttons, and the Open link last. static/chat.js is a
// browser script, so we lift the source of the functions out of the file and run them
// in a clean vm context, with heldRowWords taken from question-view.js.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
import { heldRowWords, refusalWords } from '../static/question-view.js';

const src = readFileSync(new URL('../static/chat.js', import.meta.url), 'utf8');

function liftFrom(start, name) {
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

function lift(name) {
  return liftFrom(src.indexOf('function ' + name + '('), name);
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
  assert.ok(body.includes('else lines.push(...toAnswerRowsHtml(toAnswer, Date.now(), this.sessionId, { drafts: this.heldDrafts, busy: this.heldBusy, refusal: this.heldRefusal }))'));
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

// The held-row methods: postHeldAnswer and redrawHeld are lifted from the class and run against a fake pane and a fake fetch.
const heldSandbox = { heldRowWords, refusalWords, fetch: null };
const held = vm.runInNewContext(
  '({\n' + liftFrom(src.indexOf('  async postHeldAnswer('), 'postHeldAnswer') + ',\n'
    + liftFrom(src.indexOf('  redrawHeld() {'), 'redrawHeld') + '\n})',
  heldSandbox,
);

function makePane(extra = {}) {
  return {
    sessionId: 's1',
    heldDrafts: {},
    heldBusy: new Set(),
    heldRefusal: {},
    heldView: undefined,
    redrawHeld: held.redrawHeld,
    refreshQuestions() {},
    ...extra,
  };
}

function reply(status, body) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => {
      if (body === undefined) throw new SyntaxError('not JSON');
      return body;
    },
  };
}

function recordFetch(...replies) {
  const calls = [];
  const fn = async (url, init) => {
    calls.push({ url, init });
    const next = replies.shift();
    if (next instanceof Error) throw next;
    return next;
  };
  return { fn, calls };
}

function rowsFor(pane) {
  return toAnswerRowsHtml([item], now, pane.sessionId, { drafts: pane.heldDrafts, busy: pane.heldBusy, refusal: pane.heldRefusal }).join('');
}

test('Answer posts the typed text once to the answer address', async () => {
  const f = recordFetch(reply(200, { ok: true }));
  heldSandbox.fetch = f.fn;
  const pane = makePane({ heldDrafts: { q1: 'Yes, safe' } });
  await held.postHeldAnswer.call(pane, 'q1', 'answer', 'Yes, safe');
  assert.equal(f.calls.length, 1);
  assert.equal(f.calls[0].url, 'api/chat/s1/held/q1/answer');
  assert.equal(f.calls[0].init.method, 'POST');
  assert.equal(f.calls[0].init.body, JSON.stringify({ text: 'Yes, safe' }));
  assert.equal('q1' in pane.heldDrafts, false, 'a sent draft is cleared');
  assert.equal(pane.heldBusy.size, 0);
});

test('Pass up posts once to the pass-up address with no body', async () => {
  const f = recordFetch(reply(200, {}));
  heldSandbox.fetch = f.fn;
  const pane = makePane();
  await held.postHeldAnswer.call(pane, 'q1', 'pass-up');
  assert.equal(f.calls.length, 1);
  assert.equal(f.calls[0].url, 'api/chat/s1/held/q1/pass-up');
  assert.equal(f.calls[0].init.method, 'POST');
  assert.equal(f.calls[0].init.body, undefined);
});

test('a 409 with a reason shows it under the row and keeps the typed text', async () => {
  heldSandbox.fetch = recordFetch(reply(409, { error: 'Already answered' })).fn;
  const pane = makePane({ heldDrafts: { q1: 'my reply' } });
  await held.postHeldAnswer.call(pane, 'q1', 'answer', 'my reply');
  assert.equal(pane.heldRefusal.q1, 'Already answered');
  assert.equal(pane.heldDrafts.q1, 'my reply');
  const html = rowsFor(pane);
  assert.ok(html.includes('Already answered'), html);
  assert.ok(html.includes('value="my reply"'), html);
  assert.ok(html.indexOf('Already answered') < html.indexOf('>Open</a>'), html);
});

test('a refusal with no reason, or a network error, shows the fixed wording and keeps the text', async () => {
  heldSandbox.fetch = recordFetch(reply(500)).fn;
  const a = makePane({ heldDrafts: { q1: 'keep me' } });
  await held.postHeldAnswer.call(a, 'q1', 'answer', 'keep me');
  assert.equal(a.heldRefusal.q1, 'Not sent. Your text is kept.');
  assert.equal(a.heldDrafts.q1, 'keep me');

  heldSandbox.fetch = recordFetch(new TypeError('offline')).fn;
  const b = makePane({ heldDrafts: { q1: 'keep me too' } });
  await held.postHeldAnswer.call(b, 'q1', 'answer', 'keep me too');
  assert.equal(b.heldRefusal.q1, 'Not sent. Your text is kept.');
  assert.equal(b.heldDrafts.q1, 'keep me too');
});

test('a redraw while typing keeps the text in the field', () => {
  const pane = makePane({ heldDrafts: { q1: 'half typed' } });
  assert.ok(rowsFor(pane).includes('value="half typed"'));
});

test('both buttons are disabled while a request runs, and Answer while the field is empty', async () => {
  const pane = makePane({ heldDrafts: { q1: 'ok' } });
  let during = '';
  heldSandbox.fetch = async () => { during = rowsFor(pane); return reply(200, {}); };
  await held.postHeldAnswer.call(pane, 'q1', 'answer', 'ok');
  assert.ok(during.includes('class="secondary chat-held-answer" disabled>'), during);
  assert.ok(during.includes('class="secondary chat-held-pass-up" disabled>'), during);
  const empty = rowsFor(makePane());
  assert.ok(empty.includes('class="secondary chat-held-answer" disabled>'), empty);
  assert.ok(empty.includes('class="secondary chat-held-pass-up">'), empty);
});

test('a second click while a request runs posts nothing, and an empty answer posts nothing', async () => {
  const f = recordFetch(reply(200, {}));
  heldSandbox.fetch = f.fn;
  const pane = makePane();
  const first = held.postHeldAnswer.call(pane, 'q1', 'pass-up');
  await held.postHeldAnswer.call(pane, 'q1', 'pass-up');
  await first;
  assert.equal(f.calls.length, 1);
  await held.postHeldAnswer.call(pane, 'q2', 'answer', '   ');
  assert.equal(f.calls.length, 1);
});

// Site tests: each pins one branch of toAnswerRowsHtml by the output that branch controls.
test('chat.js held guard: a null held renders rows with an empty field and an enabled pass-up button', () => {
  const html = toAnswerRowsHtml([item], now, 's1', null).join('');
  assert.ok(html.includes('class="chat-question-row chat-held-row"'), html);
  assert.ok(html.includes('value=""'), html);
  assert.ok(html.includes('class="secondary chat-held-answer" disabled>'), html);
  assert.ok(html.includes('class="secondary chat-held-pass-up">'), html);
});

test('chat.js questionId guard: a string questionId wins over a string id, and a non-string questionId is not used', () => {
  const html = toAnswerRowsHtml([{ ...item, questionId: 'q-1', id: 'q-9' }], now, 's1').join('');
  assert.ok(html.includes('data-question-id="q-1"'), html);
  assert.ok(!html.includes('q-9'), html);
  const numeric = toAnswerRowsHtml([{ ...item, questionId: 7, id: 'q-3' }], now, 's1').join('');
  assert.ok(!numeric.includes('data-question-id="7"'), numeric);
  assert.ok(numeric.includes('data-question-id="q-3"'), numeric);
});

test('chat.js drafts guard: a string draft fills the field, a non-string draft does not', () => {
  const kept = toAnswerRowsHtml([item], now, 's1', { drafts: { q1: 'typed' } }).join('');
  assert.ok(kept.includes('value="typed"'), kept);
  const dropped = toAnswerRowsHtml([item], now, 's1', { drafts: { q1: 42 } }).join('');
  assert.ok(dropped.includes('value=""'), dropped);
  assert.ok(!dropped.includes('value="42"'), dropped);
});

test('chat.js refusal guard: a string refusal shows under the row, a non-string one shows nothing', () => {
  const shown = toAnswerRowsHtml([item], now, 's1', { refusal: { q1: 'No' } }).join('');
  assert.ok(shown.includes('chat-held-refusal'), shown);
  const hidden = toAnswerRowsHtml([item], now, 's1', { refusal: { q1: true } }).join('');
  assert.ok(!hidden.includes('chat-held-refusal'), hidden);
});

test('chat.js answer guard: Answer is disabled while the row is busy or the draft is blank, enabled otherwise', () => {
  const busyHtml = toAnswerRowsHtml([item], now, 's1', { drafts: { q1: 'ok' }, busy: new Set(['q1']) }).join('');
  assert.ok(busyHtml.includes('class="secondary chat-held-answer" disabled>'), busyHtml);
  assert.ok(busyHtml.includes('class="secondary chat-held-pass-up" disabled>'), busyHtml);
  const ready = toAnswerRowsHtml([item], now, 's1', { drafts: { q1: 'ok' } }).join('');
  assert.ok(ready.includes('class="secondary chat-held-answer">'), ready);
});

test('the stylesheet gives .chat-question-row one column at 375 px with 44px buttons and no overflow', () => {
  const css = readFileSync(new URL('../static/chat.css', import.meta.url), 'utf8');
  const base = css.match(/\.chat-question-row\s*\{([^}]*)\}/);
  assert.ok(base, 'base .chat-question-row rule must exist in static/chat.css');
  assert.match(base[1], /box-sizing:\s*border-box/);
  assert.match(base[1], /overflow-x:\s*hidden/);
  const media = css.match(/@media \(max-width: 375px\) \{[\s\S]*?\n\}/);
  assert.ok(media, '@media (max-width: 375px) block must exist in static/chat.css');
  const block = media[0];
  assert.match(block, /\.chat-question-row\s*\{[^}]*grid-template-columns:\s*1fr/);
  assert.match(block, /\.chat-question-row \.chat-held-field\s*\{[^}]*width:\s*100%/);
  assert.match(block, /\.chat-question-row \.chat-held-answer, \.chat-question-row \.chat-held-pass-up\s*\{[^}]*min-height:\s*44px/);
  assert.doesNotMatch(block.slice(block.indexOf('{')), /width:\s*\d+px/);
  for (const name of ['prompt', 'confirm', 'alert']) assert.ok(!block.includes(name + '('), name);
});
