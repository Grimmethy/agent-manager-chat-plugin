// chat-restore FF-3 piece B: each archived row has an Open button that restores the chat through the plugin route and opens it.
// chat.js is a browser module that no test loads, so these are text checks of its source; the real click is checked in a browser at 375 px.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const src = readFileSync(fileURLToPath(new URL('../static/chat.js', import.meta.url)), 'utf8');
const method = (name) => {
  const at = src.indexOf('  async ' + name + '(');
  assert.ok(at >= 0, 'no method ' + name);
  return src.slice(at, src.indexOf('\n  }\n', at));
};

test('every archived row carries an Open button with the chat id', () => {
  const section = src.slice(src.indexOf('  renderArchiveSection('), src.indexOf('  async archiveChat('));
  assert.match(section, /<button type="button" class="secondary chat-switcher-restore" data-id="\$\{escapeHtml\(f\.id\)\}">Open<\/button>/);
});

test('the click on Open calls restoreChat with that id, before the archive and row handlers', () => {
  const at = src.indexOf("e.target.closest('.chat-switcher-restore')");
  assert.ok(at > 0);
  assert.match(src.slice(at, at + 200), /await this\.restoreChat\(restoreBtn\.dataset\.id\)/);
  assert.ok(at < src.indexOf("e.target.closest('.chat-switcher-archive')"));
  assert.ok(at < src.indexOf("e.target.closest('.chat-switcher-row')"));
});

test('restoreChat posts to the restore route, shows the worded answer and opens the chat only when it was restored', () => {
  const m = method('restoreChat');
  assert.match(m, /fetch\(`api\/chat\/sessions\/\$\{encodeURIComponent\(id\)\}\/restore`, \{ method: 'POST' \}\)/);
  assert.match(m, /this\.archiveNote = restoreOutcome\(status, body\)/);
  const guard = m.indexOf('if (this.archiveNote.ok) {');
  assert.ok(guard >= 0, 'the success branch exists');
  const opened = m.indexOf('this.onSelect(id)');
  assert.ok(opened > guard, 'the chat is opened only inside the success branch');
  assert.equal(m.split('this.onSelect(').length - 1, 1);
  assert.ok(m.indexOf('this.setOpen(false)') < opened);
});

test('a restore never deletes anything on the screen side', () => {
  const m = method('restoreChat');
  for (const banned of ['DELETE', "method: 'DELETE'", 'removeItem', 'unlink']) assert.ok(!m.includes(banned), banned);
});

test('a restore that worked closes the switcher, opens the chat once and refreshes twice', () => {
  const m = method('restoreChat');
  assert.equal(m.split('await this.refresh()').length - 1, 2, 'refresh runs before and after the open');
  assert.ok(m.includes('this.setOpen(false)'), 'the switcher closes on success');
  assert.equal(m.split('await this.onSelect(id)').length - 1, 1, 'the chat opens once');
  assert.ok(m.indexOf('this.setOpen(false)') < m.indexOf('await this.onSelect(id)'));
});

test('a refused restore does not block a later one: each call decides from its own answer and opens its own id', () => {
  const m = method('restoreChat');
  const set = m.indexOf('this.archiveNote = restoreOutcome(status, body)');
  const gate = m.indexOf('if (this.archiveNote.ok) {');
  assert.ok(set > 0 && gate > set, 'this call sets the answer before the gate reads it');
  assert.ok(m.indexOf('await this.onSelect(id)') > gate, 'the chat opened is the id of this call');
});
