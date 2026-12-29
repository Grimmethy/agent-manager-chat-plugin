// Questions a chat sends up the chain: the words the pane shows, the one event stream, and (as source checks and a lifted method, since no
// test loads the browser file) what static/chat.js and static/chat.css do with them at 375 px.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
import { holderName, questionRows, answerRow, answerWords, heldRowWords, refusalWords, replyRole, createQuestionWatcher } from '../static/question-view.js';

const read = (name) => readFileSync(new URL('../static/' + name, import.meta.url), 'utf8');
const chatJs = read('chat.js');
const chatCss = read('chat.css');

test('an answer item becomes plain words and a link to the questions page', () => {
  const now = Date.parse('2026-12-20T14:30:00Z');
  const words = answerWords({ who: 'ceo', text: 'Use <b>7420</b> & go', iso: '2026-12-20T14:02:00Z' }, now);
  assert.deepEqual(words, { sender: 'the CEO', text: 'Use <b>7420</b> & go', age: '28 min ago', href: '/api/questions/page' });
});

test('text with HTML markup comes back unchanged, not escaped', () => {
  const words = answerWords({ who: 'owner', text: '<img src=x onerror=alert(1)>', iso: '2026-12-20T14:00:00Z' }, Date.parse('2026-12-20T14:00:30Z'));
  assert.equal(words.text, '<img src=x onerror=alert(1)>');
  assert.equal(words.age, 'just now');
});

test('a missing field gives empty words and a malformed timestamp gives an empty age, without throwing', () => {
  const now = Date.parse('2026-12-20T14:30:00Z');
  assert.doesNotThrow(() => {
    assert.deepEqual(answerWords({}, now), { sender: '', text: '', age: '', href: '/api/questions/page' });
    assert.deepEqual(answerWords(null, now), { sender: '', text: '', age: '', href: '/api/questions/page' });
    assert.equal(answerWords({ who: 'owner', text: 't', iso: 'not a time' }, now).age, '');
    assert.equal(answerWords({ who: 'owner', text: 't', iso: '2026-12-20T14:00:00Z' }, 'bad').age, '');
  });
});

test('a refusal with a reason shows that reason unchanged', () => {
  assert.equal(refusalWords('refused', 'Question not sent: down'), 'Question not sent: down');
});

test('a refusal with no reason says the typed text is kept', () => {
  assert.equal(refusalWords('refused', ''), 'Not sent. Your text is kept.');
  assert.equal(refusalWords('refused', undefined), 'Not sent. Your text is kept.');
  assert.equal(refusalWords('refused', null), 'Not sent. Your text is kept.');
});

test('a held row has its labels, placeholder, and sender, text and age, and never throws', () => {
  const now = Date.parse('2026-12-20T14:30:00Z');
  const words = heldRowWords({ who: 'ceo', text: 'Use 7420.', iso: '2026-12-20T14:02:00Z' }, now);
  assert.equal(words.sender, 'the CEO');
  assert.equal(words.text, 'Use 7420.');
  assert.equal(words.age, '28 min ago');
  assert.equal(words.open, 'Open');
  assert.equal(words.answer, 'Answer as developer');
  assert.equal(words.passUp, 'Pass up');
  assert.equal(typeof words.placeholder, 'string');
  assert.ok(words.placeholder.length > 0);
  assert.doesNotThrow(() => heldRowWords({}, now));
  assert.doesNotThrow(() => heldRowWords(null, now));
});

test('holders are named as people read them', () => {
  assert.equal(holderName('dev-manager'), 'your manager');
  assert.equal(holderName('ceo'), 'the CEO');
  assert.equal(holderName('owner'), 'you');
  assert.equal(holderName(''), 'your manager');
});

test('a row says what is waited for and on whom, and a delivered question is gone', () => {
  const rows = questionRows([
    { localId: '1', state: 'waiting', holder: 'ceo', since: '2026-12-20T14:02:11Z', text: 'Which port?' },
    { localId: '2', state: 'not_sent', text: 'Which folder?', error: 'connection refused' },
    { localId: '3', state: 'delivered', text: 'done' },
    { localId: '4', state: 'waiting', holder: 'owner', since: '', text: 'Buy it?' },
  ]);
  assert.deepEqual(rows.map((r) => r.title), ['Waiting on the CEO since 14:02 UTC', 'Question not sent', 'Waiting on you']);
  assert.equal(rows[1].retry, true);
  assert.equal(rows[1].text, 'Which folder?');
  assert.equal(rows[1].detail, 'connection refused');
  assert.equal(rows[2].detail, 'Answer it on the Waiting questions page.');
});

test('the row words for a sending question, an unknown holder, an answer with no error, and a wait with no time', () => {
  const [sending] = questionRows([{ localId: '1', state: 'sending', text: 'q' }]);
  assert.equal(sending.title, 'Sending your question');
  const [unknown] = questionRows([{ localId: '2', state: 'waiting', holder: 'auditor', since: '', text: 'q' }]);
  assert.equal(unknown.title, 'Waiting on the auditor');
  assert.equal(unknown.detail, '');
  const [ok] = questionRows([{ localId: '3', state: 'answered', text: 'q' }]);
  assert.equal(ok.title, 'Answer received, waiting for this chat');
  assert.equal(ok.bad, false);
  const [noSince] = questionRows([{ localId: '4', state: 'waiting', holder: 'ceo', since: '', text: 'q' }]);
  assert.equal(noSince.title, 'Waiting on the CEO');
});

test('an answer that did not get into the chat says why', () => {
  const [row] = questionRows([{ localId: '1', state: 'answered', text: 'q', error: 'disk full' }]);
  assert.equal(row.title, 'Answer received, not yet in the chat');
  assert.equal(row.detail, 'disk full');
  assert.equal(row.bad, true);
});

test('an answer turn is headed by who answered', () => {
  const turn = { role: 'user', text: 'framed', answer: { who: 'your manager', text: 'Use 7420.', question: 'Which port?' } };
  assert.deepEqual(answerRow(turn), { label: 'Answer from your manager', question: 'Which port?', text: 'Use 7420.' });
  assert.equal(answerRow({ role: 'user', text: 'hi' }), null);
});

function sources() {
  const made = [];
  return {
    made,
    open: () => {
      const source = { closed: false, close() { this.closed = true; } };
      made.push(source);
      return source;
    },
  };
}

const pane = (sessionId) => ({ sessionId, root: { isConnected: true }, calls: 0, refreshQuestions() { this.calls += 1; } });

test('one stream serves every pane, tells a pane about its own chat, and closes when none waits', () => {
  const s = sources();
  const watcher = createQuestionWatcher(s.open);
  const a = pane('chat-a');
  const b = pane('chat-b');
  watcher.watch(a);
  watcher.watch(b);
  watcher.watch(a);
  assert.equal(s.made.length, 1);
  s.made[0].onmessage({ data: '{"chats":[]}' });
  assert.deepEqual([a.calls, b.calls], [1, 1], 'the first frame of a connection refreshes all');
  s.made[0].onmessage({ data: '{"chats":["chat-b"]}' });
  assert.deepEqual([a.calls, b.calls], [1, 2]);
  s.made[0].onopen();
  s.made[0].onmessage({ data: '{"chats":[]}' });
  assert.deepEqual([a.calls, b.calls], [2, 3], 'after a reconnect nothing is assumed');
  watcher.unwatch(a);
  assert.equal(s.made[0].closed, false);
  b.root.isConnected = false;
  s.made[0].onmessage({ data: '{"chats":["chat-b"]}' });
  assert.equal(s.made[0].closed, true);
});

function lift(name, nextName) {
  const start = chatJs.indexOf('  async ' + name + '(');
  const end = chatJs.indexOf('  ' + nextName + '(', start);
  assert.ok(start > 0 && end > start, name);
  return chatJs.slice(start, end);
}

async function runAsk({ value, ok }) {
  const toasts = [];
  const posts = [];
  const context = {
    encodeURIComponent,
    showToast: (text) => toasts.push(text),
    fetch: async (url, options) => {
      posts.push({ url, body: JSON.parse(options.body) });
      return { ok, status: ok ? 200 : 502, json: async () => (ok ? { ok: true } : { error: 'Question not sent: down' }) };
    },
  };
  // Two methods of the class, each made a method of one object.
  const askUp = lift('askUp', 'async postQuestion');
  const postQuestion = lift('postQuestion', 'setTitle');
  const methods = vm.runInNewContext(`({ ${askUp}, ${postQuestion} })`, context);
  const panel = { session: {}, sessionId: 'chat-x', input: { value }, askBtn: {}, refreshQuestions: async () => {}, ...methods };
  await panel.askUp();
  return { panel, toasts, posts };
}

test('Ask my manager sends the typed text and clears the box only once it was sent', async () => {
  const sent = await runAsk({ value: ' Which port? ', ok: true });
  assert.equal(sent.posts[0].url, 'api/chat/chat-x/ask');
  assert.equal(sent.posts[0].body.question, 'Which port?');
  assert.equal(sent.panel.input.value, '');
  const failed = await runAsk({ value: 'Which port?', ok: false });
  assert.equal(failed.panel.input.value, 'Which port?');
  assert.deepEqual(failed.toasts, ['Question not sent: down']);
});

test('Ask my manager with an empty box says what to do and sends nothing', async () => {
  const run = await runAsk({ value: '  ', ok: true });
  assert.equal(run.posts.length, 0);
  assert.match(run.toasts[0], /Type your question/);
});

test('the pane has the button beside Send and the strip above the input', () => {
  assert.match(chatJs, /class="action chat-send-btn">Send<\/button>\n\s*<button type="button" class="secondary chat-ask-btn"[^>]*>Ask my manager<\/button>/);
  assert.match(chatJs, /<div class="chat-question-strip" role="status" hidden><\/div>\n\s*<textarea class="chat-input"/);
  assert.match(chatJs, /new EventSource\('api\/chat\/question-events'\)/);
});

test('no send starts while the reply to an answer runs', () => {
  assert.match(chatJs, /async send\(\) \{\n\s*if \(this\.isSending \|\| this\.answering\) return;/);
});

test('the pane never asks on a timer', () => {
  const body = chatJs.slice(chatJs.indexOf('async refreshQuestions'), chatJs.indexOf('async toggleReserve'));
  assert.doesNotMatch(body, /setInterval|setTimeout/);
});

test('the strip and its buttons fit a phone: 44 px targets, wrapping, a bounded height', () => {
  assert.match(chatCss, /\.chat-question-strip button, \.chat-send-row \.chat-ask-btn \{ min-height: 44px; \}/);
  assert.match(chatCss, /\.chat-question-strip \{[^}]*max-height: 30vh[^}]*overflow-wrap: anywhere/);
});

test('an automatic reply that ran read-only says so on its heading, any other reply keeps its heading', () => {
  assert.equal(replyRole({ role: 'assistant', autoReadOnly: true }, 'Local'), 'Local \u00b7 automatic reply, ran read-only');
  assert.equal(replyRole({ role: 'assistant' }, 'Local'), 'Local');
  assert.equal(replyRole({ role: 'assistant', autoReadOnly: 'yes' }, 'Claude'), 'Claude');
  assert.match(chatJs, /replyRole\(t, assistantLabel\)/);
});
