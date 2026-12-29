// Pressing a chat's name in the tab bar must select THAT chat, not the chat added last.
// The tab button calls selectChat(tab.id); selectChat takes its placement from placeChatInStrip and its labels from chatTabs.
import test from 'node:test';
import assert from 'node:assert/strict';
import { placeChatInStrip, chatTabs } from '../static/multi-chat.js';

// Three open chats, with 'c' added last (it is the last pane).
const threeOpen = () => ({ preset: '2col', panes: ['a', 'b', 'c'] });
const titles = { a: 'Alpha', b: 'Bravo', c: 'Charlie' };

test('pressing the name of the first chat selects that chat, not the chat added last', () => {
  // Currently showing 'c' (the last-added chat).
  const placed = placeChatInStrip(threeOpen(), 'a', 'c');
  assert.equal(placed.activeId, 'a', 'the pressed chat becomes active');
  assert.notEqual(placed.activeId, 'c', 'the last-added chat must not be selected');
  assert.deepEqual(placed.state.panes, ['a', 'b', 'c'], 'an open chat keeps its pane; nothing is added or moved');
});

test('pressing the name of the last-added chat still selects that chat', () => {
  const placed = placeChatInStrip(threeOpen(), 'c', 'a');
  assert.equal(placed.activeId, 'c');
  assert.deepEqual(placed.state.panes, ['a', 'b', 'c']);
});

test('the tab marked active is the pressed chat, and every other tab is inactive', () => {
  const placed = placeChatInStrip(threeOpen(), 'a', 'c');
  const tabs = chatTabs(placed.state, titles, placed.activeId);
  assert.deepEqual(tabs.map((t) => [t.id, t.title, t.active]), [
    ['a', 'Alpha', true],
    ['b', 'Bravo', false],
    ['c', 'Charlie', false],
  ]);
});

test('pressing a name never mutates the state passed in', () => {
  const state = threeOpen();
  placeChatInStrip(state, 'a', 'c');
  assert.deepEqual(state, threeOpen());
});
