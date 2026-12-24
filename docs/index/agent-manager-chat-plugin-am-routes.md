# agent-manager-chat-plugin-am: routes/

<!-- wiki-index:start -->
Back to the [[doc/index/agent-manager-chat-plugin-am|repo map]].

## files

- `routes/__init__.py` -- an empty file
- `routes/accounts.py` -- Defines two Flask routes for listing accounts and switching the live account, returning public view data with usage snapshots.
- `routes/chat.py` -- Flask blueprint defining chat API endpoints with project registry parsing and circular import handling.
- `routes/cletus.py` -- The file defines a Flask route for POST /api/cletus/ask with SSE streaming, profile loading, and a folder guard.
- `routes/command_allowlist.py` -- Defines Flask routes for listing, updating, and querying command allowlist decisions.
- `routes/manager_link.py` -- Flask routes to read or set a manager-connected flag and to inject manager text as a user turn into a chat session.
- `routes/outreach.py` -- Defines a Flask blueprint with a POST route that posts released outreach items via a Discord client.
- `routes/questions.py` -- Defines Flask routes for questions, answers, and server-sent events using the question_link module.
- `routes/restore_plan.py` -- A Flask blueprint defining a GET route that returns a JSON restore plan from a storage directory.
- `routes/session_index.py` -- Defines three Flask routes for listing, archiving, and restoring chat sessions using the session_index module.
- `routes/sidebar_state.py` -- Defines Flask routes for GET and POST on /api/chat/sidebar-state to manage dashboard sidebar state flags.
- `routes/spend_report.py` -- A Flask blueprint defining a GET route that builds and returns a JSON spend report from account usage data.
<!-- wiki-index:end -->
