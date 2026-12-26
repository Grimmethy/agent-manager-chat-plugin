// static/response-queue-mount.js
// Mounts the response queue panel (FF-4 helpers) above the chat boxes.
// Loads on mount, on the Retry tap, on the host's layout message and when the
// tab becomes visible again. No timers, no polling.

export const UNAVAILABLE_TEXT = 'Response queue unavailable - reload to retry.';

function findOrCreateMount(doc) {
  let node = doc.querySelector('.rq-mount');
  if (!node) {
    node = doc.createElement('div');
    node.className = 'rq-mount';
    const body = doc.body;
    if (body.firstChild && typeof body.insertBefore === 'function') body.insertBefore(node, body.firstChild);
    else body.appendChild(node);
  }
  return node;
}

// opts: { doc, win, fetchFn, storage, matchMediaFn, loadView }. Never throws.
export async function mountPanel(opts) {
  let node = null;
  try {
    const { doc, win, fetchFn, storage, matchMediaFn } = opts;
    node = findOrCreateMount(doc);
    let view = null;
    try {
      view = await opts.loadView();
    } catch (err) {
      view = null;
    }
    if (!view || typeof view.loadQueue !== 'function' || typeof view.renderPanel !== 'function' ||
        typeof view.readOpenSetting !== 'function' || typeof view.writeOpenSetting !== 'function') {
      node.textContent = UNAVAILABLE_TEXT;
      return null;
    }
    // The chat page may live behind the host plugin proxy (e.g. /api/plugins/.../proxy/chat);
    // in that case the relative address would hit the plugin, not the dashboard. Pass the
    // current pathname so loadQueue can pick the root address when needed.
    const pathname = (win && win.location && win.location.pathname) || undefined;
    const refresh = async () => {
      try {
        const state = await view.loadQueue(fetchFn, pathname);
        node.innerHTML = view.renderPanel(state, view.readOpenSetting(storage, matchMediaFn));
      } catch (err) {
        node.textContent = UNAVAILABLE_TEXT;
      }
    };
    node.addEventListener('toggle', (ev) => {
      const t = ev && ev.target;
      if (t && t.tagName === 'DETAILS') view.writeOpenSetting(storage, !!t.open);
    }, true);
    node.addEventListener('click', (ev) => {
      const t = ev && ev.target;
      const btn = t && typeof t.closest === 'function' ? t.closest('[data-action="retry"]') : null;
      if (btn) refresh();
    });
    if (win && typeof win.addEventListener === 'function') {
      win.addEventListener('message', (ev) => {
        if (ev && ev.data && ev.data.type === 'agent-manager-chat-layout') refresh();
      });
    }
    if (doc && typeof doc.addEventListener === 'function') {
      doc.addEventListener('visibilitychange', () => {
        if (doc.visibilityState === 'visible') refresh();
      });
    }
    await refresh();
    return { refresh, node };
  } catch (err) {
    try { if (node) node.textContent = UNAVAILABLE_TEXT; } catch (e) { /* nothing more to do */ }
    return null;
  }
}

if (typeof document !== 'undefined' && typeof window !== 'undefined') {
  const start = () => mountPanel({
    doc: document,
    win: window,
    fetchFn: (url, options) => fetch(url, options),
    storage: (() => { try { return window.localStorage; } catch (e) { return null; } })(),
    matchMediaFn: typeof window.matchMedia === 'function' ? (q) => window.matchMedia(q) : null,
    loadView: () => import('./response-queue-view.js'),
  });
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
}
