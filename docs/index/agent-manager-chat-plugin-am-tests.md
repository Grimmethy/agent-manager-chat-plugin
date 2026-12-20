# agent-manager-chat-plugin-am: tests/

<!-- wiki-index:start -->
Back to the [[doc/index/agent-manager-chat-plugin-am|repo map]].

## test

- `tests/test_chat_sessions.py` -- It contains Python unit tests for chat_sessions streaming with tools, covering event ordering, coalescing, tool event pairing, error handling, and text preservation.
- `tests/test_chat_sessions_footer.py` -- It contains Python unittest test cases for chat_sessions footer enforcement and retry logic.
- `tests/test_chat_sessions_profession.py` -- It tests that list_sessions returns a profession field set to developer for one chat and None for another.
- `tests/test_chat_sessions_recovered_reply.py` -- Tests verify recovered_reply handling for chat sessions with footer-only or empty final responses.
- `tests/test_chat_stop_end.py` -- A Python unittest file testing server-side chat end and stop behavior.
- `tests/test_cletus_freeze.py` -- Tests for cletus_freeze covering the freeze state file, owner-only release, and freeze persistence across restarts.
- `tests/test_cletus_freeze_commands.py` -- It contains Python unit tests for freeze and release commands using mocks without Discord or a model.
- `tests/test_cletus_gateway_freeze_gate.py` -- A Python test file containing unit tests for the cletus_freeze_gate module using mocks and fake classes.
- `tests/test_cletus_member_branch.py` -- It contains Python unittest test cases for the member branch of cletus_reply.make_handler.
- `tests/test_cletus_ping_one_member.py` -- A Python unit test file with fake Discord objects testing the owner's ping command for one member.
- `tests/test_cletus_profile_resolver.py` -- A Python test file containing unittest cases for profile resolution, save validation, and folder guard logic.
- `tests/test_cletus_reply_auto_freeze.py` -- Tests verify that auto-freeze triggers on secrets or rule violations and skips sending.
- `tests/test_cletus_reply_ping.py` -- Tests for cletus_reply.handle_ping_one_member using mocked discord and outgoing_filter modules.
- `tests/test_node_client_util.py` -- Unit tests for node_client_util.run_node_with_tempfile covering argument construction, JSON payload writing, timeout propagation, and temp file cleanup.
- `tests/test_outgoing_filter.py` -- Tests for blocking private code, secrets, and emails, rewriting blocked replies, and logging each block by hash.
- `tests/test_outgoing_guard_routing.py` -- A Python unittest module testing routing of Discord sends through an outgoing filter guard function.
- `tests/test_outgoing_private_topics.py` -- Tests for outgoing_filter guard_and_send, check, and private_topic_hit functions using unittest and mocks.
- `tests/test_security_profile.py` -- It contains a Python unittest class verifying a TOML file has nine specific keys, values, no absolute paths, and no model names.
- `tests/test_wikilink_resolver.py` -- The file contains Python unit tests for a wikilink resolver using a fake command and temporary files.

## other

- `tests/chat-premium-css.test.js` -- A Node test file that reads static/chat.css and asserts four premium CSS selectors exist with correct amber color and no nowrap or fixed widths.
<!-- wiki-index:end -->
