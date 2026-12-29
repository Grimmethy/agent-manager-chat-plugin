# agent-manager-chat-plugin-am: routes/

<!-- wiki-index:start -->
Back to the [[doc/index/agent-manager-chat-plugin-am|repo map]].

## files

- `routes/__init__.py` -- an empty file
- `routes/accounts.py` -- Defines two Flask routes for listing accounts and switching the live account, returning public view data with usage snapshots.
- `routes/chat.py` -- A Flask blueprint defining chat API routes and helper functions for project selection and tagging.
- `routes/cletus.py` -- The file defines a Flask route for POST /api/cletus/ask with SSE streaming, profile loading, and a folder guard.
- `routes/command_allowlist.py` -- Defines Flask routes for listing, updating, and querying command allowlist decisions.
- `routes/manager_link.py` -- Flask routes exposing GET/PATCH for the manager link flag and POST for incoming manager text.
- `routes/outreach.py` -- Defines a Flask blueprint with a POST route that posts released outreach items via a Discord client.
- `routes/questions.py` -- A Flask blueprint defining API routes for questions, answers, and delivery with a required header.
- `routes/restore_plan.py` -- A Flask blueprint defining a GET route that returns a JSON restore plan from a storage directory.
- `routes/session_index.py` -- Defines three Flask routes for listing, archiving, and restoring chat sessions using the session_index module.
- `routes/sidebar_state.py` -- Defines Flask routes for GET and POST on /api/chat/sidebar-state to manage dashboard sidebar state flags.
- `routes/spend_report.py` -- A Flask blueprint defining a GET route that builds and returns a JSON spend report from account usage data.
<!-- wiki-index:end -->
