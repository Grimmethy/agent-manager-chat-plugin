# agent-manager-chat-plugin-am: tests/

<!-- wiki-index:start -->
Back to the [[doc/index/agent-manager-chat-plugin-am|repo map]].

## chat

- `tests/chat-css-handback.test.js` -- Node tests for the hand-back CSS rules verifying flex layout, width constraints, and media query placement.
- `tests/chat-premium-css.test.js` -- A Node test file that reads static/chat.css and asserts four premium CSS selectors exist with correct amber color and no nowrap or fixed widths.

## test

- `tests/test_approval_buttons.py` -- The file contains Python unit tests for the cletus_approval_buttons module.
- `tests/test_chat_best_model.py` -- Unit tests verifying that owner-page chats start on the first Claude model and fall back on usage limits.
- `tests/test_chat_duty.py` -- A Python unittest file verifying dev-manager profession data, chat duty storage, and duty skill loading behavior.
- `tests/test_chat_rounds.py` -- It contains Python unit tests for chat_rounds, chat_handoff, and related modules.
- `tests/test_chat_sessions.py` -- It contains Python unit tests for chat_sessions streaming with tools, covering event ordering, coalescing, tool event pairing, error handling, and text preservation.
- `tests/test_chat_sessions_footer.py` -- It contains Python unittest test cases for chat_sessions footer enforcement and retry logic.
- `tests/test_chat_sessions_profession.py` -- It tests that list_sessions returns a profession field set to developer for one chat and None for another.
- `tests/test_chat_sessions_recovered_reply.py` -- Tests verify recovered_reply handling for chat sessions with footer-only or empty final responses.
- `tests/test_chat_sessions_summary.py` -- Tests the summarize_older function using a fake summarizer and mocked window tokens.
- `tests/test_chat_stop_end.py` -- A Python unittest file testing server-side chat end and stop behavior.
- `tests/test_cletus_asks.py` -- The file contains Python unit tests for the cletus_asks module's approval button workflow.
- `tests/test_cletus_attachment_notice.py` -- It contains Python unit tests for the cletus_snapshot.attachment_notice function.
- `tests/test_cletus_bot_turns.py` -- Unit tests for the cletus_bot_turns module covering turn limits, human resets, gaps, and table loading.
- `tests/test_cletus_discord_example_config.py` -- Python tests verifying the example Discord config contains required permission comments and defaults.
- `tests/test_cletus_freeze.py` -- Tests for the freeze state module handling freeze release, persistence, and alert callbacks.
- `tests/test_cletus_freeze_commands.py` -- Tests for freeze and release commands using fakes, verifying state changes and confirmation messages.
- `tests/test_cletus_gateway_freeze_gate.py` -- It contains Python unit tests for a freeze gate module using mocks and async helpers.
- `tests/test_cletus_handler.py` -- A Python unittest file containing seven test methods for a handler module's reword, privacy, frozen, ledger, escalation, and held-reply behaviors.
- `tests/test_cletus_handler_page.py` -- Tests handler page logic with mocked profile loading, persona resolution, and request retrieval.
- `tests/test_cletus_handler_profile.py` -- A Python test file checking a cletus-handler profile and its persona text.
- `tests/test_cletus_handler_wake.py` -- The file contains Python unit tests for the cletus_handler_wake module using mocks and temporary directories.
- `tests/test_cletus_listed_members.py` -- Tests the listed members rule for determining if a bot should answer a message.
- `tests/test_cletus_member_branch.py` -- A Python test file containing unit tests for the cletus member branch handler functionality.
- `tests/test_cletus_orders_handler_ask.py` -- Tests for cletus_orders.needs_pass when the owner asks the handler to reply.
- `tests/test_cletus_owner_best_model.py` -- Unit tests for a Discord bot feature that routes owner messages to the best available AI model.
- `tests/test_cletus_ping_one_member.py` -- A Python unittest file containing fake Discord objects and test cases for a ping command handler.
- `tests/test_cletus_profile_resolver.py` -- Tests for profile resolution, save validation, and folder access control in routes/cletus.py.
- `tests/test_cletus_reply_auto_freeze.py` -- It contains Python unit tests for auto-freeze behavior in the cletus reply module.
- `tests/test_cletus_reply_ping.py` -- It contains Python unit tests for the handle_ping_command function with mock Discord objects.
- `tests/test_cletus_timing.py` -- The file contains fake-clock timing tests for an acknowledgement window with no external service calls.
- `tests/test_cletus_url.py` -- Tests verify that cletus_model and ollama_client read the Ollama URL from the environment on each call.
- `tests/test_discord_ready_status.py` -- A Python unittest file containing ten tests verifying that a Discord gateway status function reports degraded when configured channels are unreadable.
- `tests/test_held_questions.py` -- The file defines test cases for held question handling with a fake dashboard and session state in a temp folder.
- `tests/test_job_comments.py` -- Tests route_thread_comment for owner and member comment routing and storage.
- `tests/test_job_discord.py` -- It contains Python test code for job_discord with fake Discord client and event loop utilities.
- `tests/test_job_events.py` -- It contains Python unit tests for job_events module functions to_event and read_new.
- `tests/test_job_store.py` -- Unit tests for the job store verifying persistence, atomic writes, damage handling, and default store singleton.
- `tests/test_job_threads.py` -- It contains Python unittest test cases for job messages and job threads modules.
- `tests/test_local_tool_client_alias.py` -- Tests verifying the LocalToolClientError alias and stream_plan_with_tools behavior.
- `tests/test_manager_link_routes.py` -- Tests manager-link API routes for connection state and incoming manager messages in chat sessions.
- `tests/test_manager_summary.py` -- It contains Python unit tests for the manager_summary module with stubbed HTTP calls.
- `tests/test_node_client_util.py` -- Tests run_node_with_tempfile verifies argument construction, JSON payload writing, timeout propagation, and temp file cleanup.
- `tests/test_outgoing_filter.py` -- It defines unit tests for an outgoing filter that blocks private code, secrets, and emails, rewrites replies, and logs blocks by hash.
- `tests/test_outgoing_guard_routing.py` -- It defines a test class verifying that Discord sends in cletus_reply route through outgoing_filter.guard_and_send_async.
- `tests/test_outgoing_private_topics.py` -- Tests for the outgoing filter choke point handling private topics, absolute paths, and send failures.
- `tests/test_owner_acts.py` -- It defines tests for owner Discord request handling including freeze, deduplication, and filtering behavior.
- `tests/test_question_to_answer.py` -- The file contains unit tests for answer selection, question-to-answer conversion, and a questions API route.
- `tests/test_role_activation_route.py` -- Unit tests for the role activation API route verifying response format, empty ledger, and unreadable ledger handling.
- `tests/test_security_profile.py` -- It contains a Python unittest class verifying a TOML file has nine specific keys, values, no absolute paths, and no model names.
- `tests/test_wikilink_resolver.py` -- The file contains Python unit tests for a wikilink resolver using a fake command and temporary files.

## other

- `tests/__init__.py` -- an empty file
- `tests/handback.test.js` -- A Node.js test file verifying the validateReason, buildHandback, and summarizeHandbacks functions from static/handback.js.
- `tests/manager-link.test.js` -- Tests ManagerLink behavior and verifies chat.js calls loadManagerLink inside setSession's changed-chat block.
- `tests/sessions-view-filter.test.js` -- Tests case-insensitive filtering of session rows and chat entries, handling nulls, whitespace, and missing fields.
<!-- wiki-index:end -->
