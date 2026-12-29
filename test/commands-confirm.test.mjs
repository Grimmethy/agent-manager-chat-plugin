import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { renderCommandsHtml } from '../static/commands-view.js';

// chat.js sends the Confirm/Deny body from the card's data-digest; these tests cover what the card carries.
const proposal = (extra = {}) => ({ proposalId: 'cmd-1', repo: '/r', argv: ['python3', 'x'], why: 'why', status: 'pending', decidedAt: null, ...extra });

test('a pending proposal with a digest puts that digest on the card and has Confirm and Deny', () => {
  const html = renderCommandsHtml({ commandProposals: [proposal({ digest: 'abc123' })] });
  assert.match(html, /data-digest="abc123"/);
  assert.match(html, /cmd-confirm/);
  assert.match(html, /cmd-deny/);
});

test('a pending proposal without a digest has no buttons and says to reload to see the wording', () => {
  const html = renderCommandsHtml({ commandProposals: [proposal()] });
  assert.doesNotMatch(html, /cmd-confirm|cmd-deny/);
  assert.match(html, /Reload to see the current wording/);
});

test('a press sends the digest of the card it stands on, and a card without one sends nothing', async () => {
  const src = readFileSync(new URL('../static/chat.js', import.meta.url), 'utf8');
  const at = src.indexOf('  async decideCommand(btn) {');
  const body = src.slice(at, src.indexOf('\n  }\n', at) + 4).replace('async decideCommand', 'async function decideCommand');
  const calls = [];
  const fetchFake = async (url, options) => { calls.push([url, options]); return { ok: true, json: async () => ({ session: {} }) }; };
  const decide = new Function('fetch', 'showToast', `${body}; return decideCommand;`)(fetchFake, () => {});
  const pane = { session: { id: 's1' }, setSession() {}, render() {}, async load() {} };
  const press = (digest) => decide.call(pane, { classList: { contains: () => true }, closest: () => ({ dataset: { proposal: 'cmd-1', digest }, querySelectorAll: () => [] }) });
  await press('abc123');
  await press('');
  assert.equal(calls.length, 1);
  assert.equal(calls[0][0], 'api/chat/s1/command/cmd-1/confirm');
  assert.deepEqual(JSON.parse(calls[0][1].body), { digest: 'abc123' });
  assert.equal(calls[0][1].headers['Content-Type'], 'application/json');
});
