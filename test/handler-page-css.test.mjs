// Pure text checks on static/handler-page.css, plus one render of static/handler-page.js: a long unbroken request word
// must wrap inside its block instead of squeezing the column to one letter per line.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { handlerPageHtml } from '../static/handler-page.js';

// Comments are stripped first so a /* note */ above a rule does not become part of its first selector.
const css = readFileSync(fileURLToPath(new URL('../static/handler-page.css', import.meta.url)), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');

// Every declaration block whose selector list mentions `selector`.
function blocksFor(selector) {
  const out = [];
  for (const m of css.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    const sels = m[1].split(',').map((s) => s.trim());
    if (sels.includes(selector)) out.push(m[2]);
  }
  return out;
}

const esc = (s) =>
  String(s)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');

test('.handler-page-request .wq-words wraps long words instead of overflowing one letter per line', () => {
  const block = blocksFor('.handler-page-request .wq-words').join(' ');
  assert.ok(block, 'no rule for .handler-page-request .wq-words');
  assert.match(block, /white-space\s*:\s*normal/i, 'words must wrap (white-space: normal)');
  assert.match(block, /overflow-wrap\s*:\s*anywhere/i, 'a long unbroken word must break (overflow-wrap: anywhere)');
});

test('.handler-page-requests is capped to its container width so a long word cannot widen the column', () => {
  const block = blocksFor('.handler-page-requests').join(' ');
  assert.match(block, /max-width\s*:\s*100%/i, '.handler-page-requests must set max-width: 100%');
});

test('a 60-character unbroken request word renders inside the wq-words element of its handler-page-request block', () => {
  const word = 'a'.repeat(60);
  const html = handlerPageHtml(
    {
      page: 'p',
      errors: [],
      waiting: [{ id: 'q1', asker: 'Dana', asker_id: 'u1', words: word, since: 'not-a-date' }],
    },
    esc,
  );
  assert.match(html, new RegExp('<div class="handler-page-request">[\\s\\S]*?<div class="wq-words">' + word + '</div>'));
});
