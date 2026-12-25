import test from 'node:test';
import assert from 'node:assert/strict';
import { loadQueue } from '../static/response-queue-view.js';

// A fake fetch that records the URL it was called with. No network call is made.
function recordingFetch(body, status = 200) {
  const calls = [];
  const fn = async (url) => {
    calls.push(url);
    return { ok: status >= 200 && status < 300, status, json: async () => body };
  };
  return { fn, calls };
}

test('loadQueue behind the plugin proxy requests the root address /api/response-queue', async () => {
  const f = recordingFetch({ queue: [] });
  await loadQueue(f.fn, '/api/plugins/agent-manager-chat-plugin/proxy/chat');
  assert.deepEqual(f.calls, ['/api/response-queue']);
});

test('loadQueue on a plain page requests the relative address api/response-queue', async () => {
  const f = recordingFetch({ queue: [] });
  await loadQueue(f.fn, '/chat');
  assert.deepEqual(f.calls, ['api/response-queue']);
});

test('loadQueue with no pathname requests the relative address api/response-queue', async () => {
  const f = recordingFetch({ queue: [] });
  await loadQueue(f.fn);
  assert.deepEqual(f.calls, ['api/response-queue']);
});

test('loadQueue behind the proxy still resolves ok:true and returns the queued items', async () => {
  const items = [{ kind: 'role-question', holder: 'architect' }, { kind: 'answer-awaiting-reply', chatId: 'chat-7' }];
  const f = recordingFetch({ queue: items });
  const state = await loadQueue(f.fn, '/api/plugins/agent-manager-chat-plugin/proxy/chat');
  assert.equal(state.ok, true);
  assert.deepEqual(state.items, items);
});
