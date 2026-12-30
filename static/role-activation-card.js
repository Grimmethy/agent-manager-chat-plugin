// Per-role activation card renderer. Pure: takes plain data, returns markup.
// Fits a 375px-wide screen: the card is capped at 375px and its content is one row.

export const CARD_MAX_WIDTH_PX = 375;

function esc(value) {
  return String(value)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function countText(count) {
  return Number.isInteger(count) && count >= 0 ? String(count) : 'count unknown';
}

function sinceText(timestamp) {
  if (typeof timestamp !== 'string') return 'since unknown';
  if (Number.isNaN(new Date(timestamp).getTime())) return 'since unknown';
  return `since ${timestamp.slice(0, 10)}`;
}

function missedText(missedCount) {
  return Number.isInteger(missedCount) && missedCount >= 0
    ? `missed: ${missedCount}`
    : 'missed unknown';
}

// summary: { role, count, first_activation_timestamp } as produced per role by summarize_by_role.
// Returns one line of markup: role name, activation count and since date, then the missed count.
export function renderRoleCard(summary, missedCount) {
  const s = summary || {};
  const role = s.role ? String(s.role) : 'unknown role';
  const count = countText(s.count);
  const since = sinceText(s.first_activation_timestamp);
  const missed = missedText(missedCount);
  const activations = `${count} activations ${since}`;
  return `<div class="role-card" style="max-width:${CARD_MAX_WIDTH_PX}px"><span class="role-name">${esc(role)}</span> <span class="role-activations">${esc(activations)}</span> <span class="role-missed">${esc(missed)}</span></div>`;
}
