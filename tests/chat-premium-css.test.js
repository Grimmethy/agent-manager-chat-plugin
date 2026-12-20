// Checks the premium-toggle CSS in static/chat.css by reading the file.
// Run with: node --test tests/chat-premium-css.test.js
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const css = fs.readFileSync(path.join(__dirname, '..', 'static', 'chat.css'), 'utf8');

function ruleBody(selector) {
  const re = new RegExp('(^|\\n)' + selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '\\s*\\{([^}]*)\\}', 'm');
  const m = css.match(re);
  return m ? m[2] : null;
}

const selectors = ['.chat-premium-label', '.chat-premium-amber', '.chat-premium-btn', '.chat-premium-note'];

test('each premium selector has its own rule on its own line', () => {
  for (const s of selectors) {
    assert.ok(ruleBody(s) !== null, 'missing rule for ' + s);
  }
});

test('.chat-premium-amber uses the amber colour #F5A623', () => {
  const body = ruleBody('.chat-premium-amber');
  assert.ok(body && body.includes('#F5A623'), 'amber rule lacks #F5A623');
});

test('premium rules do not force nowrap or fixed widths that overflow 375px', () => {
  const blocks = selectors.map(ruleBody).filter(Boolean);
  for (const body of blocks) {
    assert.ok(!/white-space\s*:\s*nowrap/.test(body), 'nowrap in premium rule');
    const w = body.match(/(?:^|;|\s)width\s*:\s*(\d+)px/);
    if (w) assert.ok(Number(w[1]) <= 375, 'fixed width above 375px: ' + w[1]);
  }
});
