// The transcript rows an answer and an automatic reply arrive as, from static/question-view.js: pure calls, no network, clock or file access.
import test from 'node:test';
import assert from 'node:assert/strict';
import { answerRow, replyRole } from '../static/question-view.js';

test('replyRole keeps the base heading unless the reply ran automatically read-only', () => {
  assert.equal(replyRole({ role: 'assistant' }, 'Assistant'), 'Assistant');
  assert.equal(replyRole({ role: 'assistant', autoReadOnly: false }, 'Assistant'), 'Assistant');
  assert.equal(replyRole({ role: 'assistant', autoReadOnly: 'true' }, 'Assistant'), 'Assistant');
  assert.equal(replyRole(null, 'Assistant'), 'Assistant');
});

test('replyRole says an automatic read-only reply ran read-only, on the base heading', () => {
  assert.equal(replyRole({ autoReadOnly: true }, 'Assistant'), 'Assistant \u00b7 automatic reply, ran read-only');
  assert.match(replyRole({ autoReadOnly: true }, 'Assistant'), /automatic reply, ran read-only$/);
});

test('answerRow labels an answer with who gave it, and carries the question and text', () => {
  assert.deepEqual(
    answerRow({ answer: { who: 'ceo', question: 'Which port?', text: '7420' } }),
    { label: 'Answer from ceo', question: 'Which port?', text: '7420' },
  );
});

test('answerRow is null for a turn with no answer', () => {
  assert.equal(answerRow({}), null);
  assert.equal(answerRow(null), null);
  assert.equal(answerRow({ role: 'user', text: 'hi' }), null);
});

test('answerRow gives empty strings, not undefined, for a missing question or text', () => {
  assert.deepEqual(
    answerRow({ answer: { who: 'owner' } }),
    { label: 'Answer from owner', question: '', text: '' },
  );
});
