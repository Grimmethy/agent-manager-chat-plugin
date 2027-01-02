// Pure-text checks on the held-question-row CSS in static/chat.css.
// The held row must fit at 375 px without horizontal overflow: no `white-space: nowrap`,
// no fixed width above 375 px, and the 375 px media rule must lay it out as a single
// column with full-width field and 44 px buttons.
//
// Run with: node --test test/chat-held-row-css.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const css = readFileSync(fileURLToPath(new URL('../static/chat.css', import.meta.url)), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');

// Every declaration block whose selector list mentions `selector`.
function blocksFor(selector) {
  const out = [];
  for (const m of css.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    const sels = m[1].split(',').map((s) => s.trim());
    if (sels.includes(selector)) out.push(m[2]);
  }
  return out;
}

// Every declaration block INSIDE `@media <query>` whose selector list mentions `selector`.
function mediaBody(query) {
  const start = css.indexOf('@media ' + query);
  if (start === -1) throw new Error('no @media ' + query + ' block');
  const open = css.indexOf('{', start);
  let depth = 0;
  for (let i = open; i < css.length; i++) {
    if (css[i] === '{') depth++;
    else if (css[i] === '}') {
      depth--;
      if (depth === 0) return css.slice(open + 1, i);
    }
  }
  throw new Error('unbalanced @media ' + query + ' block');
}

function mediaBlocksFor(query, selector) {
  const out = [];
  for (const m of mediaBody(query).matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    const sels = m[1].split(',').map((s) => s.trim());
    if (sels.includes(selector)) out.push(m[2]);
  }
  return out;
}

test('.chat-question-row base rule does not force nowrap or fixed width', () => {
  const blocks = blocksFor('.chat-question-row');
  for (const b of blocks) {
    assert.ok(!/white-space\s*:\s*nowrap/.test(b), 'nowrap in .chat-question-row');
    const w = b.match(/(?:^|[;,\s])width\s*:\s*(\d+)px/);
    if (w) assert.ok(Number(w[1]) <= 375, 'fixed width above 375 px: ' + w[1]);
  }
});

test('.chat-question-row .chat-held-field has min-width: 0 and full width', () => {
  const blocks = blocksFor('.chat-question-row .chat-held-field');
  assert.ok(blocks.length > 0, '.chat-question-row .chat-held-field has no rule');
  const combined = blocks.join(' ');
  assert.match(combined, /min-width\s*:\s*0/, 'held field needs min-width: 0 to allow shrinking');
  assert.match(combined, /width\s*:\s*100%/, 'held field needs width: 100%');
});

test('the 375 px media rule lays out the held row as a single column', () => {
  const body = mediaBody('(max-width: 375px)');
  assert.match(body, /\.chat-question-row\s*\{\s*display\s*:\s*grid/, 'held row must use grid at 375 px');
  assert.match(body, /grid-template-columns\s*:\s*1fr/, 'held row must be one column at 375 px');
});

test('the 375 px media rule gives the held field full width and the buttons 44 px height', () => {
  const fieldBlocks = mediaBlocksFor('(max-width: 375px)', '.chat-question-row .chat-held-field');
  assert.ok(fieldBlocks.length > 0, '.chat-held-field has no rule inside @media (max-width: 375px)');
  const fieldCombined = fieldBlocks.join(' ');
  assert.match(fieldCombined, /width\s*:\s*100%/, 'held field must be 100% wide at 375 px');
  assert.match(fieldCombined, /min-width\s*:\s*0/, 'held field must have min-width: 0 at 375 px');

  const btnBlocks = mediaBlocksFor('(max-width: 375px)', '.chat-question-row .chat-held-answer');
  assert.ok(btnBlocks.length > 0, '.chat-held-answer has no rule inside @media (max-width: 375px)');
  const btnCombined = btnBlocks.join(' ');
  assert.match(btnCombined, /min-height\s*:\s*44px/, 'held answer button must be 44 px tall at 375 px');
  assert.match(btnCombined, /width\s*:\s*100%/, 'held answer button must be 100% wide at 375 px');
});

test('held-row rules never set white-space: nowrap or a fixed width above 375 px', () => {
  const selectors = [
    '.chat-question-row',
    '.chat-question-row .chat-held-field',
    '.chat-question-row .chat-held-answer',
    '.chat-question-row .chat-held-pass-up',
  ];
  for (const sel of selectors) {
    const blocks = blocksFor(sel);
    for (const b of blocks) {
      assert.ok(!/white-space\s*:\s*nowrap/.test(b), sel + ' has nowrap');
      const w = b.match(/(?:^|[;,\s])width\s*:\s*(\d+)px/);
      if (w) assert.ok(Number(w[1]) <= 375, sel + ' has fixed width above 375 px: ' + w[1]);
    }
  }
});
