import test from 'node:test';
import assert from 'node:assert/strict';
import { filterRows, filterChats } from '../static/sessions-view.js';

test('filterRows matches case-insensitively on name, cwd and host', () => {
  const rows = [
    { id: '1', name: 'Alpha Build', cwd: '/srv/app', host: 'grimm' },
    { id: '2', name: 'beta', cwd: '/Home/Work', host: 'wok' },
  ];
  assert.deepEqual(filterRows(rows, 'ALPHA').map((r) => r.id), ['1']);
  assert.deepEqual(filterRows(rows, 'home/work').map((r) => r.id), ['2']);
  assert.deepEqual(filterRows(rows, 'GRIMM').map((r) => r.id), ['1']);
});

test('filterRows trims the query: "  Foo " matches "foo"', () => {
  const rows = [{ id: '1', name: 'foo' }, { id: '2', name: 'bar' }];
  assert.deepEqual(filterRows(rows, '  Foo ').map((r) => r.id), ['1']);
});

test('filterRows does not match fields it does not search', () => {
  const rows = [{ id: 'foo', name: 'bar', cwd: '', host: '' }];
  assert.deepEqual(filterRows(rows, 'foo'), []);
});

test('filterChats matches case-insensitively on title, provider/model label and model', () => {
  const rows = [
    { id: '1', title: 'Deploy Notes', provider: 'claude', model: 'opus' },
    { id: '2', title: 'other', provider: 'local', model: 'qwen3' },
  ];
  assert.deepEqual(filterChats(rows, 'DEPLOY').map((r) => r.id), ['1']);
  assert.deepEqual(filterChats(rows, 'local · qwen3').map((r) => r.id), ['2']);
  assert.deepEqual(filterChats(rows, 'QWEN').map((r) => r.id), ['2']);
  assert.deepEqual(filterChats(rows, 'claude · opus').map((r) => r.id), ['1']);
});

test('filterChats trims the query: "  Foo " matches "foo"', () => {
  const rows = [{ id: '1', title: 'Foo chat' }, { id: '2', title: 'bar' }];
  assert.deepEqual(filterChats(rows, '  Foo ').map((r) => r.id), ['1']);
});

test('empty, whitespace-only and null queries return the same array reference', () => {
  const rows = [{ id: '1', name: 'a', title: 'a' }];
  assert.strictEqual(filterRows(rows, ''), rows);
  assert.strictEqual(filterRows(rows, '   '), rows);
  assert.strictEqual(filterRows(rows, null), rows);
  assert.strictEqual(filterChats(rows, ''), rows);
  assert.strictEqual(filterChats(rows, '   '), rows);
  assert.strictEqual(filterChats(rows, null), rows);
});

test('a null row and a missing field neither throw nor match', () => {
  const rows = [null, { id: '1', name: 'Foo' }, { id: '2' }];
  assert.doesNotThrow(() => filterRows(rows, 'foo'));
  assert.deepEqual(filterRows(rows, 'foo').map((r) => r.id), ['1']);
  assert.deepEqual(filterRows(rows, 'zzz'), []);
  assert.doesNotThrow(() => filterChats(rows, 'foo'));
  assert.deepEqual(filterChats(rows, 'zzz'), []);
  assert.deepEqual(filterChats([null, { id: '3', title: 'Foo' }], 'foo').map((r) => r.id), ['3']);
});
