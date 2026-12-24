# agent-manager-chat-plugin-am: src/cletus/

<!-- wiki-index:start -->
Back to the [[doc/index/agent-manager-chat-plugin-am|repo map]].

## files

- `src/cletus/conversation.js` -- It exports a conversation state machine with states, stop words, and handler functions for owner and member actions.
- `src/cletus/handler.js` -- It defines two async event handlers, a privacy-decision function, an opening message, and re-ask strings for a conversation system.
- `src/cletus/status-line.js` -- JavaScript code exporting a function to render a one-line status text for a conversation based on its state.
- `src/cletus/summary.js` -- It exports a function that generates a daily summary of waiting or blocked threads by joining their names, states, and times.
<!-- wiki-index:end -->
