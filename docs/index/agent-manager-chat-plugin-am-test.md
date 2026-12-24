# agent-manager-chat-plugin-am: test/

<!-- wiki-index:start -->
Back to the [[doc/index/agent-manager-chat-plugin-am|repo map]].

## chat

- `test/chat-css.test.mjs` -- A Node test file that verifies dark theme, layout, touch, and scrollbar CSS rules in chat.css.
- `test/chat-effects.test.mjs` -- The file contains Node.js tests for chat UI animation effects, reduced motion handling, and CSS token validation.
- `test/chat-paragraphs.test.mjs` -- Unit tests for chatSegmentsWithStamps that split assistant text into paragraphs with arrival-time stamps.
- `test/chat-preempt-text.test.mjs` -- Unit tests for buildPreemptText that verify formatted output for killed, spared, busy, mixed, and unknown action rows.
- `test/chat-scrollbar.test.mjs` -- It tests that chat.css styles scrollbars with 12px width, blue rounded track and thumb, fallback colors, contrast ratios, and hidden scrollbars.

## cletus

- `test/cletus-conversation.test.js` -- It contains Node.js tests for conversation state transitions, stop word detection, privacy blocking, and history immutability.
- `test/cletus-handler.test.js` -- The file contains JavaScript tests for a Cletus handler module, covering conversation lifecycle, privacy checks, and reply generation.
- `test/cletus-status-line.test.js` -- JavaScript tests verifying the renderCletusStatus function handles waiting, blocked, idle, active, stopped, and null states correctly.
- `test/cletus-summary.test.js` -- It contains six Node.js tests for a daily summary function that lists waiting and blocked threads.

## edits

- `test/edits-band.test.mjs` -- It contains Node.js tests checking chat.js and chat.css for the Edits band implementation.
- `test/edits-view.test.mjs` -- Tests for pure functions editsFromResponse, editsBand, editsPatchBody, and editsToggleOutcome in edits-view.js.

## mini

- `test/mini-card.test.mjs` -- It is a Node test file importing constants and functions from mini-card.js and asserting their behavior.
- `test/mini-mount.test.mjs` -- A Node test file verifying miniChatsFromRows and renderMiniMount helpers with a fake DOM.

## pane

- `test/pane-header.test.mjs` -- Tests verify chat.js and multi-chat.js contain header-related code patterns using regex assertions.
- `test/pane-state.test.mjs` -- The file contains Node.js tests for pane-state.js, checking paneState, needKey, criticalOf, connectedFromStatus, statusFromError, and source-text assertions on chat.js and chat.css.

## profession

- `test/profession-palette.test.mjs` -- Tests for profession palette validation, distance calculations, colour contrast, preview rendering and DOM output.
- `test/profession-view.test.mjs` -- Tests for profession-view.js helpers and source-text checks of chat.js and chat.css.

## other

- `test/account-strip-view.test.mjs` -- Node.js tests for the account strip view module covering bar levels, windows, and banner logic.
- `test/archived-open.test.mjs` -- Tests verify chat.js source code for archive restore button rendering, click handling, and restoreChat method behavior.
- `test/attention-view.test.mjs` -- It contains Node.js tests for attentionStep and shouldChime functions.
- `test/commands-view.test.mjs` -- Tests for the commands-view renderer, chat.js integration, and CSS styling.
- `test/dockview-grid.test.mjs` -- The file tests a dockview grid adapter's behavior, wiring, and integration with multi-chat.js.
- `test/lost-turn-stream.test.mjs` -- Tests a send method that handles chat streams ending with or without a final frame.
- `test/multi-chat.test.mjs` -- The file contains Node.js tests for multi-chat layout, serialization, and pane management functions.
- `test/premium-view.test.mjs` -- It contains Node test cases for four premium-view functions covering status parsing, band rendering, patch body generation, and toggle outcomes.
- `test/question-view.test.mjs` -- The file contains Node.js tests for question view functions and chat.js behavior at 375 px.
- `test/refresh-gate.test.mjs` -- Five tests verify createRefreshGate behavior and one test verifies chat.js wiring.
- `test/response-queue-view.test.mjs` -- Node.js tests for response queue view functions using fixtures and mocked storage.
- `test/reviewer-loader.test.js` -- Tests loadReviewedTask for loaded and not_loaded outcomes, shape, and absence of timer calls.
- `test/sessions-view.test.mjs` -- The file contains Node.js tests for a sessions-view module's formatting and ordering functions.
- `test/sidebar-flags.test.mjs` -- A Node test file verifying sidebar flag parsing, notice text generation, and DOM flag application behaviors.
- `test/stop-view.test.mjs` -- Tests for createRunStore's stop behavior, view state, and mini-card rendering using mocked fetch and DOM.
- `test/swap-view.test.mjs` -- Tests for providerLabel, swapOptions, offerText, and swapBody functions with various inputs and expected outputs.
- `test/tools-view.test.mjs` -- Tests renderToolsHtml output, chat.js integration, and chat.css styling selectors.
- `test/top-bar.test.mjs` -- It tests multi-chat.js and chat.js source text for top bar wiring, open-chat buttons, session switcher, and new chat behavior.
- `test/usage_dial_component.test.mjs` -- It contains Node.js tests for a usage dial component covering fraction conversion, color picking, formatting, state resolution, HTML rendering, change detection, and source inspection.
<!-- wiki-index:end -->
