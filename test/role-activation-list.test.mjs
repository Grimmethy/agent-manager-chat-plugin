import { test } from 'node:test';
import assert from 'node:assert/strict';
import { loadRoleActivations, mountRoleActivations } from '../static/role-activation-list.js';

// Stand-in fetch: resolves to a response-like object built from `body` and `status`.
function fetchReturning(body, status = 200) {
  return async (path) => {
    assert.equal(path, 'api/chat/role-activations');
    return { ok: status >= 200 && status < 300, status, json: async () => body };
  };
}

function fetchRejecting() {
  return async () => { throw new Error('network down'); };
}

// Stand-in container: plain properties, no DOM.
function container() {
  return { innerHTML: '', textContent: '' };
}

test('two roles: one line per role with count, first time and the missed count', async () => {
  const c = container();
  await mountRoleActivations(c, fetchReturning({
    ok: true,
    roles: {
      reviewer: { count: 3, first_activation_timestamp: '2026-01-05T10:00:00Z' },
      builder: { count: 7, first_activation_timestamp: '2026-02-11T08:30:00Z' },
    },
    missed: 2,
  }));
  const cards = c.innerHTML.match(/<div class="role-card"/g) || [];
  assert.equal(cards.length, 2);
  assert.match(c.innerHTML, /reviewer/);
  assert.match(c.innerHTML, /3 activations since 2026-01-05/);
  assert.match(c.innerHTML, /builder/);
  assert.match(c.innerHTML, /7 activations since 2026-02-11/);
  assert.match(c.innerHTML, /missed: 2/);
});

test('no roles: one plain line saying no role has run yet', async () => {
  const c = container();
  await mountRoleActivations(c, fetchReturning({ ok: true, roles: {}, missed: 0 }));
  assert.equal(c.textContent, 'No role has run yet.');
  assert.equal(c.innerHTML, '');
});

test('refusal (503 with ok:false): one plain failure line and mount does not throw', async () => {
  const c = container();
  await assert.doesNotReject(mountRoleActivations(c, fetchReturning({ ok: false, error: 'x' }, 503)));
  assert.equal(c.textContent, 'The role counts could not be read.');
  assert.equal(c.innerHTML, '');
});

test('no answer (fetch rejects): the same failure line and mount does not throw', async () => {
  const c = container();
  await assert.doesNotReject(mountRoleActivations(c, fetchRejecting()));
  assert.equal(c.textContent, 'The role counts could not be read.');
});

test('a role name holding markup is shown as escaped text, not as an element', async () => {
  const c = container();
  await mountRoleActivations(c, fetchReturning({
    ok: true,
    roles: { '<img src=x onerror=alert(1)>': { count: 1, first_activation_timestamp: '2026-03-01T00:00:00Z' } },
    missed: 0,
  }));
  assert.match(c.innerHTML, /&lt;img src=x onerror=alert\(1\)&gt;/);
  assert.doesNotMatch(c.innerHTML, /<img/);
});

test('loadRoleActivations reports failure for a body without ok:true', async () => {
  const result = await loadRoleActivations(fetchReturning({ roles: {} }));
  assert.equal(result.ok, false);
});

// No container to fill: mount returns without making the GET or throwing.
test('no container: mount resolves without calling fetch', async () => {
  let called = false;
  const fetchSpy = async () => { called = true; return { ok: true, status: 200, json: async () => ({ ok: true, roles: {}, missed: 0 }) }; };
  await assert.doesNotReject(mountRoleActivations(null, fetchSpy));
  assert.equal(called, false);
});
