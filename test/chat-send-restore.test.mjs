// Unit tests for restoreSentText in static/chat.js -- the pure function that decides what goes back
// in the input box when a send is refused as "already running". static/chat.js is a browser script,
// so we lift the function's source out of the file and evaluate it in a clean vm context.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const src = readFileSync(new URL('../static/chat.js', import.meta.url), 'utf8');
const start = src.indexOf('function restoreSentText');
assert.notEqual(start, -1, 'restoreSentText must be defined in static/chat.js');
const braceStart = src.indexOf('{', start);
let depth = 0;
let end = -1;
for (let j = braceStart; j < src.length; j++) {
  if (src[j] === '{') depth++;
  else if (src[j] === '}') {
    depth--;
    if (depth === 0) { end = j; break; }
  }
}
assert.notEqual(end, -1, 'restoreSentText body must close');
const restoreSentText = vm.runInNewContext(src.slice(start, end + 1) + '\n;restoreSentText', {});

test('empty box returns the sent text unchanged', () => {
  assert.equal(restoreSentText('hello there', ''), 'hello there');
});

test('whitespace-only box is treated as empty', () => {
  assert.equal(restoreSentText('hello there', '   \n '), 'hello there');
});

test('new text typed during the reply is kept after the sent text', () => {
  const text = restoreSentText('first question', 'second thought');
  assert.ok(text.includes('first question'));
  assert.ok(text.includes('second thought'));
  assert.ok(text.indexOf('first question') < text.indexOf('second thought'), 'sent text first');
  assert.equal(text, 'first question\nsecond thought');
});

test('box equal to the sent text (ignoring whitespace) is not duplicated', () => {
  assert.equal(restoreSentText('same text', 'same text'), 'same text');
  assert.equal(restoreSentText('same text', '  same text \n'), 'same text');
});
