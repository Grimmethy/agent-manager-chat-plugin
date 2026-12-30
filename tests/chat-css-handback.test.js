// static/chat.css: hand-back rules (FF-1). Run: node --test tests/chat-css-handback.test.js
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const css = readFileSync(fileURLToPath(new URL('../static/chat.css', import.meta.url)), 'utf8');

// Body of a top-level rule whose selector is exactly `selector` (e.g. '.handback').
function ruleBody(selector) {
  const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const m = css.match(new RegExp('(^|\\n)' + escaped + ' \\{([^}]*)\\}', 'm'));
  assert.ok(m, 'rule ' + selector + ' must exist in static/chat.css');
  return m[2];
}

// Text inside the first top-level @media block whose header starts with `header`, found by brace matching.
function mediaBlock(header) {
  const start = css.indexOf(header);
  assert.notEqual(start, -1, 'media block ' + header + ' must exist');
  const open = css.indexOf('{', start);
  let depth = 0;
  for (let i = open; i < css.length; i++) {
    if (css[i] === '{') depth++;
    else if (css[i] === '}') {
      depth--;
      if (depth === 0) return css.slice(open + 1, i);
    }
  }
  assert.fail('unterminated media block ' + header);
}

test('.handback is a flex column with min-width 0', () => {
  const body = ruleBody('.handback');
  assert.match(body, /display:\s*flex/);
  assert.match(body, /flex-direction:\s*column/);
  assert.match(body, /min-width:\s*0/);
});

test('.handback-reason is width 100% with box-sizing border-box', () => {
  const body = ruleBody('.handback-reason');
  assert.match(body, /width:\s*100%/);
  assert.match(body, /box-sizing:\s*border-box/);
});

test('hand-back rules declare no px, rem, em or vw width', () => {
  for (const sel of ['.handback', '.handback-reason', '.handback-reasons']) {
    const body = ruleBody(sel);
    assert.doesNotMatch(body, /(^|[;\s])(min-|max-)?width:\s*[\d.]+(px|rem|em|vw)\b/, sel + ' must not have a fixed width');
  }
});

test('.handback-reasons wraps with overflow-wrap anywhere', () => {
  assert.match(ruleBody('.handback-reasons'), /overflow-wrap:\s*anywhere/);
});

test('.handback button width 100% sits inside the @media (max-width: 375px) block', () => {
  const block = mediaBlock('@media (max-width: 375px)');
  const m = block.match(/\.handback button \{([^}]*)\}/);
  assert.ok(m, '.handback button must be inside the 375px media block');
  assert.match(m[1], /width:\s*100%/);
});
