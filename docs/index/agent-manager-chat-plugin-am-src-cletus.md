# agent-manager-chat-plugin-am: src/cletus/

<!-- wiki-index:start -->
Back to the [[doc/index/agent-manager-chat-plugin-am|repo map]].

## files

- `src/cletus/conversation.js` -- JavaScript conversation state machine with idle, active, waiting, blocked, and stopped states.
- `src/cletus/handler.js` -- A JavaScript module connecting owner and member events to the conversation state machine.
- `src/cletus/status-line.js` -- JavaScript code exporting a function to render a one-line status text for a conversation based on its state.
- `src/cletus/summary.js` -- It exports a function that generates a daily summary of waiting or blocked threads by joining their names, states, and times.
<!-- wiki-index:end -->
