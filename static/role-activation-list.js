// The role-activation list shown in the "All chats" list. Reads GET api/chat/role-activations once per call
// (no timer) and writes into its own container only, so a failure here never stops the chat list.
// Lines are made by renderRoleCard (static/role-activation-card.js); role names are escaped there.

import { renderRoleCard } from './role-activation-card.js';

const ROUTE = 'api/chat/role-activations';
const EMPTY_TEXT = 'No role has run yet.';
const FAIL_TEXT = 'The role counts could not be read.';

// Returns { ok: true, roles, missed } only for an OK response whose body says ok === true with a roles object.
// Every other outcome (refusal, rejected fetch, unparseable body) returns { ok: false }. Never throws.
export async function loadRoleActivations(fetchFn) {
  try {
    const res = await fetchFn(ROUTE);
    if (!res || !res.ok) return { ok: false };
    const body = await res.json();
    if (!body || body.ok !== true || !body.roles || typeof body.roles !== 'object') return { ok: false };
    return { ok: true, roles: body.roles, missed: body.missed };
  } catch (e) {
    return { ok: false };
  }
}

// Makes one GET and fills `container`: one line per role, or one plain line for "no roles" or a failure.
// Role names are put in as text through renderRoleCard's escaping, never as raw markup.
export async function mountRoleActivations(container, fetchFn) {
  if (!container) return;
  const result = await loadRoleActivations(fetchFn);
  if (!result.ok) {
    container.textContent = FAIL_TEXT;
    return;
  }
  const names = Object.keys(result.roles);
  if (names.length === 0) {
    container.textContent = EMPTY_TEXT;
    return;
  }
  container.innerHTML = names
    .map((name) => {
      const value = result.roles[name];
      const summary = value && typeof value === 'object' ? { ...value, role: name } : { role: name };
      return renderRoleCard(summary, result.missed);
    })
    .join('');
}
