import test from 'node:test';
import assert from 'node:assert/strict';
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
