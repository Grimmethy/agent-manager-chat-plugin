// The role beside the duty in the All chats list: the real row of static/chat.js, fed the way the multi-chat page feeds it.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { roleDutyText } from '../static/profession-view.js';

const read = (name) => readFileSync(fileURLToPath(new URL('../static/' + name, import.meta.url)), 'utf8');
const chatJs = read('chat.js');
const start = chatJs.indexOf('\n  renderRow(') + 1;
const renderRow = chatJs.slice(start, chatJs.indexOf('\n  }\n', start) + 4);
const page = read('multi-chat.js');
const line = page.split('\n').find((l) => l.includes('getProfessions:'));

test('the multi-chat page hands its list the shipped professions, and the row shows role and duty', () => {
  assert.ok(line, 'multi-chat.js passes getProfessions');
  const { getProfessions } = new Function('miniPalette', `return {${line}}`)(JSON.parse(read('professions.json')));
  const Row = new Function('roleDutyText', 'escapeHtml', `return class {\n${renderRow}\n};`)(roleDutyText, (t) => String(t));
  const row = Object.assign(new Row(), { getProfessions });
  const html = row.renderRow({ id: 'a', title: 't', fullTitle: 't', provider: 'claude' }, false, { profession: 'ceo', duty: 'Goal Checker' });
  assert.match(html, /<div class="chat-switcher-role">CEO · Goal Checker<\/div>/);
  assert.doesNotMatch(row.renderRow({ id: 'a', title: 't' }, false, {}), /chat-switcher-role/);
});

test('before the professions are read the row shows no role, and nothing breaks', () => {
  const { getProfessions } = new Function('miniPalette', `return {${line}}`)(null);
  assert.equal(getProfessions(), null);
  assert.equal(roleDutyText(getProfessions(), { profession: 'ceo' }), '');
});
