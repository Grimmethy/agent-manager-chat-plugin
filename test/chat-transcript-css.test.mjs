// Checks the chat message list's containment rules in static/chat.css by reading the style sheet.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

// Comments are stripped first so a rule that survives only inside a /* ... */ block is not found.
const css = readFileSync(fileURLToPath(new URL('../static/chat.css', import.meta.url)), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');

function ruleBody(selector) {
  const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const m = css.match(new RegExp(`(^|[\\s,}])${escaped}\\s*\\{([^}]*)\\}`, 'm'));
  assert.ok(m, `no rule for ${selector} in static/chat.css`);
  return m[2];
}

test('.chat-transcript is its own layout box and still scrolls', () => {
  const body = ruleBody('.chat-transcript');
  assert.match(body, /contain:\s*layout\b/);
  assert.match(body, /overflow-y:\s*auto\b/);
  assert.match(body, /flex:\s*1\b/);
  assert.match(body, /min-height:\s*0\b/);
});

test('messages in the list skip layout when off screen, with a size estimate', () => {
  const body = ruleBody('.chat-transcript > *');
  assert.match(body, /content-visibility:\s*auto\b/);
  assert.match(body, /contain-intrinsic-size:\s*auto\s+\d+px/);
});

test('the off-screen skip declarations are live CSS and the transcript keeps its containment', () => {
  assert.match(ruleBody('.chat-transcript'), /contain:\s*layout\b/);
  assert.match(ruleBody('.chat-transcript > *'), /content-visibility:\s*auto\b/);
});
