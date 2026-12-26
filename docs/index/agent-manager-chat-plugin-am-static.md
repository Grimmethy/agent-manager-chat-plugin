# agent-manager-chat-plugin-am: static/

<!-- wiki-index:start -->
Back to the [[doc/index/agent-manager-chat-plugin-am|repo map]].

## chat

- `static/chat-effects.css` -- It defines CSS variables, animations, and classes for chat pane state effects like shaking, pulsing, and disconnecting.
- `static/chat-effects.js` -- It exports pure functions that compute CSS effect classes and markers from a state object and reduced motion setting.
- `static/chat.css` -- It defines CSS variables, scrollbars, and styles for a chat panel with switcher menus and terminal rows.
- `static/chat.js` -- It imports modules and defines event listeners and utility functions for a chat interface.

## handler

- `static/handler-page.css` -- Styles the handler page panel, its summary, text, errors, and waiting question rows.
- `static/handler-page.js` -- Builds the handler page HTML, formats timestamps, and resolves the page from a session.

## mini

- `static/mini-card-preview.html` -- An HTML page titled Mini card preview that displays swipe demos and preview lists for professions and states.
- `static/mini-card-preview.js` -- It reads professions.json and draws example mini-cards for every profession and state.
- `static/mini-card.css` -- CSS defining styles for mini cards, rows, tiles, buttons, and the active chat card.
- `static/mini-card.js` -- A JavaScript module defining constants, pure functions for chat card models, swipe direction detection, and DOM rendering for a mini card UI.

## profession

- `static/profession-palette.js` -- It exports colour helpers and a DOM renderer for a profession palette preview.
- `static/profession-view.js` -- It defines pure functions for parsing profession API responses and rendering a profession selector band.

## professions

- `static/professions-preview.html` -- It displays a heading, a status paragraph, a palette root div, and loads a JavaScript module.
- `static/professions-preview.js` -- Fetches professions.json and renders a preview, validating the palette and displaying status messages.
- `static/professions.json` -- Contains a JSON palette mapping twelve profession IDs to distinct hex colours and three reserved status colours.

## response

- `static/response-queue-mount.js` -- JavaScript module mounting a response queue panel above chat boxes with event-driven refresh logic.
- `static/response-queue-view.css` -- CSS rules for response queue panel layout, spacing, and sizing.
- `static/response-queue-view.js` -- Pure helpers for the response queue panel: URL selection, body parsing, rendering, and open-state storage.

## other

- `static/account-strip-view.js` -- JavaScript functions for formatting account usage data and managing a low-balance banner state.
- `static/attention-view.js` -- It exports keyOf, attentionStep, and shouldChime functions for computing attention state and chime decisions.
- `static/cletus-status.js` -- A JavaScript module that fetches a Discord status endpoint and displays a fixed dismissible button when the connection is not active.
- `static/commands-view.js` -- It exports a DOM-free renderer that converts command proposals and executions into escaped HTML cards with confirm and deny buttons.
- `static/dockview-grid.js` -- Defines window.DockviewGrid, a dockview-core adapter with addPane, onClose, and dispose methods.
- `static/edits-view.js` -- It defines functions for parsing edits API responses, building a UI band, and toggling edits state.
- `static/handback.js` -- A JavaScript module exporting validateReason, buildHandback, summarizeHandbacks, and a constant for unsaved handback delay.
- `static/manager-link.js` -- JavaScript class implementing a per-chat manager link toggle button with fetch-based state management.
- `static/multi-chat.js` -- It defines pure state-management functions and browser-only rendering for a multi-pane chat layout.
- `static/pane-state.js` -- Pure functions computing a chat pane's colour, state word, classes, marker, and note from a session and list.
- `static/premium-view.js` -- It defines functions for premium toggle view logic, color constants, and HTTP response handling.
- `static/question-view.js` -- Defines holder names, question row formatting, answer row formatting, reply role labeling, and an event stream question watcher.
- `static/refresh-gate.js` -- A rate gate for an async refresh function with injectable timing for testability.
- `static/sessions-view.js` -- It exports DOM-free helpers for session switcher display logic including title truncation, status words, duration formatting, and terminal row formatting.
- `static/sidebar-flags.js` -- It defines constants and functions to parse chat sidebar flags from an API response and apply them to a page root element.
- `static/stop-view.js` -- Defines a run store with methods to track chat turns, handle stop requests, and generate view data for rendering.
- `static/stream-idle.js` -- Exports a one-shot idle guard that aborts a fetch when no stream data arrives within a configurable window.
- `static/swap-view.js` -- Four exported pure functions for provider labels, swap options, offer text, and swap request bodies.
- `static/tools-view.js` -- A JavaScript module exporting an esc function and a renderToolsHtml function that generates HTML for assistant tool results.
<!-- wiki-index:end -->
