# agent-manager-chat-plugin-am: static/

<!-- wiki-index:start -->
Back to the [[doc/index/agent-manager-chat-plugin-am|repo map]].

## chat

- `static/chat-effects.css` -- It defines CSS variables, animations, and classes for chat pane state effects like shaking, pulsing, and disconnecting.
- `static/chat-effects.js` -- It exports pure functions that compute CSS effect classes and markers from a state object and reduced motion setting.
- `static/chat.css` -- It defines CSS variables, scrollbars, and styles for a chat panel with headers, switchers, and handoffs.
- `static/chat.js` -- A JavaScript module importing vendor and view modules, defining a Map, an EventSource, a Set, and a function.

## handler

- `static/handler-page.css` -- CSS file defining styles for a chat handler page including a 375px media query.
- `static/handler-page.js` -- Builds the handler page HTML, formats timestamps, and resolves the page from a session.

## mini

- `static/mini-card-preview.html` -- An HTML page titled Mini card preview that displays swipe demos and preview lists for professions and states.
- `static/mini-card-preview.js` -- It reads professions.json and draws example mini-cards for every profession and state.
- `static/mini-card.css` -- CSS defining styles for mini cards, rows, tiles, buttons, and the active chat card.
- `static/mini-card.js` -- A JavaScript module defining constants, pure functions for chat card models and swipe direction, and DOM builders for mini tiles.

## profession

- `static/profession-palette.js` -- It exports colour helpers and a DOM renderer for a profession palette preview.
- `static/profession-view.js` -- JavaScript functions that parse profession API responses and render the profession band and role duty text.

## professions

- `static/professions-preview.html` -- It displays a heading, a status paragraph, a palette root div, and loads a JavaScript module.
- `static/professions-preview.js` -- Fetches professions.json and renders a preview, validating the palette and displaying status messages.
- `static/professions.json` -- A JSON file listing thirteen profession colours and three reserved colours.

## response

- `static/response-queue-mount.js` -- It exports a mountPanel function and auto-starts it when the document is ready.
- `static/response-queue-view.css` -- CSS rules for response queue panel layout, spacing, and sizing.
- `static/response-queue-view.js` -- Pure helpers for the response queue panel: URL selection, body parsing, rendering, and open-state storage.

## other

- `static/account-strip-view.js` -- JavaScript functions for formatting account usage data and managing a low-balance banner state.
- `static/attention-view.js` -- It exports keyOf, attentionStep, and shouldChime functions for computing attention state and chime decisions.
- `static/cletus-status.js` -- JavaScript showing why Cletus is not on Discord, only when he is not connected, fitting a 375 px screen.
- `static/commands-view.js` -- JavaScript module rendering assistant command proposals and executions as HTML with Confirm and Deny buttons.
- `static/dockview-grid.js` -- A JavaScript IIFE defining window.DockviewGrid as an adapter over dockview-core for multi-chat pane management.
- `static/edits-view.js` -- It defines functions for parsing edits API responses, building a UI band, and toggling edits state.
- `static/handback.js` -- A JavaScript module exporting validateReason, buildHandback, summarizeHandbacks, and a constant for unsaved handback delay.
- `static/manager-link.js` -- JavaScript class implementing a per-chat manager link toggle button with fetch-based state management.
- `static/multi-chat.js` -- The file defines pure layout state helpers and a browser adapter for managing multiple chat panes.
- `static/pane-state.js` -- Pure functions computing a chat pane's colour, state word, classes, marker, and note from a session and list.
- `static/premium-view.js` -- It defines functions for premium toggle view logic, color constants, and HTTP response handling.
- `static/question-view.js` -- JavaScript functions rendering question and answer rows, plus an event stream watcher for chat panes.
- `static/refresh-gate.js` -- A rate gate for an async refresh function with injectable timing for testability.
- `static/role-activation-card.js` -- A JavaScript function that renders a per-role activation card with role name, count, date, and missed count.
- `static/sessions-view.js` -- The file defines utility functions for formatting session data, including titles, timers, status labels, and token counts.
- `static/sidebar-flags.js` -- It defines constants and functions to parse chat sidebar flags from an API response and apply them to a page root element.
- `static/stop-view.js` -- Defines a run store with methods to track chat turns, handle stop requests, and generate view data for rendering.
- `static/stream-idle.js` -- A JavaScript module exporting a STREAM_IDLE_MS constant and a createIdleGuard function that aborts stalled chat streams after inactivity.
- `static/swap-view.js` -- Four exported pure functions for provider labels, swap options, offer text, and swap request bodies.
- `static/tools-view.js` -- A JavaScript module exporting an esc function and a renderToolsHtml function that generates HTML for assistant tool results.
- `static/typed-text.js` -- Exports a typedText store that keeps per-chat input text in memory across pane remounts.
- `static/wake-view.js` -- JavaScript functions that render wake and round band UI states and parse their PATCH outcomes.
<!-- wiki-index:end -->
