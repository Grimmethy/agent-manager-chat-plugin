# agent-manager-chat-plugin-am: test/

<!-- wiki-index:start -->
Back to the [[doc/index/agent-manager-chat-plugin-am|repo map]].

## chat

- `test/chat-css.test.mjs` -- A Node test file that verifies dark theme, layout, touch, and scrollbar CSS rules in chat.css.
- `test/chat-effects.test.mjs` -- The file contains Node.js tests for chat UI animation effects including reduced motion handling and CSS class application.
- `test/chat-name-press.test.mjs` -- Tests verify that pressing a chat name selects that chat and does not mutate the input state.
- `test/chat-pane-opens.test.mjs` -- Node tests verifying ChatPane construction and input value population with typed text.
- `test/chat-paragraphs.test.mjs` -- Unit tests for chatSegmentsWithStamps that split assistant text into paragraphs with arrival-time stamps.
- `test/chat-preempt-text.test.mjs` -- Unit tests for buildPreemptText that verify formatted output for killed, spared, busy, mixed, and unknown action rows.
- `test/chat-question-rows.test.mjs` -- Unit tests for toAnswerRowsHtml and renderQuestions that verify HTML output, escaping, and fallback behavior.
- `test/chat-scrollbar.test.mjs` -- It tests that chat.css styles scrollbars with 12px width, blue rounded track and thumb, fallback colors, contrast ratios, and hidden scrollbars.

## cletus

- `test/cletus-conversation.test.js` -- A Node.js test file verifying conversation state transitions, stop word detection, privacy blocking, and history immutability.
- `test/cletus-handler.test.js` -- It contains CommonJS tests for a Cletus conversation handler with fake dependencies and timestamps.
- `test/cletus-status-layout.test.js` -- Layout checks for the Discord status strip in static/cletus-status.js using a fake document and fetch stub.
- `test/cletus-status-line.test.js` -- JavaScript tests verifying the renderCletusStatus function handles waiting, blocked, idle, active, stopped, and null states correctly.
- `test/cletus-summary.test.js` -- It contains six Node.js tests for a daily summary function that lists waiting and blocked threads.

## commands

- `test/commands-confirm.test.mjs` -- Node test file verifying command proposal HTML rendering and the confirm/deny button behavior in chat.js.
- `test/commands-view.test.mjs` -- Node test file verifying command HTML rendering, escaping, chat.js integration, and CSS styling for command cards.

## edits

- `test/edits-band.test.mjs` -- It contains Node.js tests checking chat.js and chat.css for the Edits band implementation.
- `test/edits-view.test.mjs` -- Tests for pure functions editsFromResponse, editsBand, editsPatchBody, and editsToggleOutcome in edits-view.js.

## handler

- `test/handler-block-draw.test.mjs` -- Tests handler page drawing, toggle state, error handling, and session resolution logic via source inspection.
- `test/handler-page-css.test.mjs` -- Tests that CSS wraps long words in .wq-words and that a 60-character unbroken request word renders inside its block.
- `test/handler-page.test.mjs` -- Tests the handler page HTML builder for escaping, empty lists, shape, and timestamp formatting.

## mini

- `test/mini-card.test.mjs` -- The file contains Node.js tests for a mini-card module's model, swipe, row, and rendering functions.
- `test/mini-mount.test.mjs` -- A Node test file verifying mini chat row rendering, tile colors, activation, and error states.

## pane

- `test/pane-header.test.mjs` -- Tests verify chat.js and multi-chat.js contain header-related code patterns using regex assertions.
- `test/pane-state.test.mjs` -- The file contains Node.js tests for pane-state.js, checking paneState, needKey, criticalOf, connectedFromStatus, statusFromError, and source-text assertions on chat.js and chat.css.

## profession

- `test/profession-palette.test.mjs` -- Tests the profession palette validation, colour distance, preview rendering, and text contrast logic.
- `test/profession-view.test.mjs` -- Tests for profession-view.js helpers and source-text checks of chat.js and chat.css.

## question

- `test/question-view-reply-rows.test.mjs` -- Tests for replyRole and answerRow functions from question-view.js.
- `test/question-view.test.mjs` -- The file tests answerWords, refusalWords, heldRowWords, holderName, questionRows, answerRow, and source checks for chat.js and chat.css.

## response

- `test/response-queue-mount.test.mjs` -- The file contains Node.js tests for a response queue panel, covering rendering, loading, mounting, and accessibility behaviors.
- `test/response-queue-view-pathname.test.mjs` -- Node tests verifying loadQueue resolves /api/response-queue from plugin proxy paths and plain pages.
- `test/response-queue-view.test.mjs` -- Tests queueUrl, itemsOf, loadQueue, renderPanel, waitsOn, and open-setting storage round-trip behavior.

## role

- `test/role-activation-card.test.mjs` -- Node tests for the role activation card renderer verifying output format, escaping, and width constraints.
- `test/role-duty.test.mjs` -- Node tests verifying the role duty text function and multi-chat page wiring using extracted browser code.

## other

- `test/__init__.py` -- Makes the test directory a Python package to avoid shadowing the stdlib test package.
- `test/account-strip-view.test.mjs` -- Node.js tests for the account strip view module covering bar levels, windows, and banner logic.
- `test/archived-open.test.mjs` -- Tests archived chat restore button implementation and restoreChat method behavior via source code inspection.
- `test/attention-view.test.mjs` -- It contains Node.js tests for attentionStep and shouldChime functions.
- `test/dockview-grid.test.mjs` -- The file tests a dockview grid adapter's behavior, wiring, and HTML script loading order.
- `test/handback-controls.test.mjs` -- A Node.js test file checking hand-back control source text in chat.js.
- `test/handoffs-line.test.mjs` -- Node tests for the handoffs line in the session switcher verifying count display, stop button, and refresh order.
- `test/lost-turn-stream.test.mjs` -- Tests that a stream ending without a final frame shows a failed turn and keeps the user message.
- `test/multi-chat.test.mjs` -- The file contains Node.js tests for multi-chat layout, serialization, and pane management functions.
- `test/premium-view.test.mjs` -- It contains Node test cases for four premium-view functions covering status parsing, band rendering, patch body generation, and toggle outcomes.
- `test/refresh-gate.test.mjs` -- Five tests verify createRefreshGate behavior and one test verifies chat.js wiring.
- `test/restore-outcome.test.mjs` -- Tests the restoreOutcome function that determines success messages and status handling for chat restoration.
- `test/reviewer-loader.test.js` -- Tests loadReviewedTask for loaded and not_loaded outcomes, shape, and absence of timer calls.
- `test/sessions-view.test.mjs` -- The file contains Node.js tests for a sessions-view module's formatting and ordering functions.
- `test/sidebar-flags.test.mjs` -- A Node test file verifying sidebar flag parsing, notice text generation, and DOM flag application behaviors.
- `test/stop-view.test.mjs` -- Tests for createRunStore's stop behavior, view state, and mini-card rendering using mocked fetch and DOM.
- `test/stream-idle.test.mjs` -- The file contains eight tests for a stream idle guard that aborts stalled streams after a configurable timeout.
- `test/swap-view.test.mjs` -- Tests for providerLabel, swapOptions, offerText, and swapBody functions with various inputs and expected outputs.
- `test/test_role_commands.py` -- Unit tests verifying the role command check function handles valid, invalid, and shell-joined inputs.
- `test/tools-view.test.mjs` -- Tests renderToolsHtml output, chat.js integration, and chat.css styling selectors.
- `test/top-bar.test.mjs` -- Node test assertions checking static JavaScript source text for top bar wiring patterns.
- `test/typed-text.test.mjs` -- Node tests for the typedText store and its integration with the chat pane loadSession method.
- `test/usage_dial_component.test.mjs` -- It contains Node.js tests for a usage dial component covering fraction conversion, color picking, formatting, state resolution, HTML rendering, change detection, and source inspection.
- `test/wake-view.test.mjs` -- The file tests the wake-view module's self-start and rounds band logic using Node's test runner.
<!-- wiki-index:end -->
