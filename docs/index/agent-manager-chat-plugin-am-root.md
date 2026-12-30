# agent-manager-chat-plugin-am: root folder

<!-- wiki-index:start -->
Back to the [[doc/index/agent-manager-chat-plugin-am|repo map]].

## agent

- `agent_client.py` -- A Python client that queries session agent hosts for developer terminal sessions with multi-host support and stale session cleanup.
- `agent_hosts.py` -- Defines a Host namedtuple and functions to parse session-agent URLs from environment variables.

## build

- `build_fingerprints.py` -- It defines a Python script that generates private and public fingerprint JSON files from a repo visibility input.
- `build_outgoing_fingerprints.py` -- It is a Python script that builds a private-code index by hashing text files and subtracting published content.
- `build_repo_index.py` -- A Python script that builds a JSON index of GitHub repository visibility for local git checkouts.

## chat

- `chat_audit.py` -- It defines regex patterns, constants, and functions to audit chat tool usage and behavioral violations.
- `chat_consult.py` -- The file defines a module that routes conversational requests to professions using keyword matching tables.
- `chat_handoff.py` -- It defines constants, functions, and a module docstring describing chat handoff behavior.
- `chat_rounds.py` -- The file contains Python code for managing chat round scheduling with handoff coordination and persistent switch storage.
- `chat_sandbox.py` -- It defines chat sandbox policy functions for deciding write permissions and change routes based on edit modes.
- `chat_sessions.py` -- The file defines chat session constants and imports modules for a conversational AI panel with tool access.
- `chat_wake.py` -- The file defines a Python module that watches a questions folder and enqueues questions to active chats via a handoff queue.

## claude

- `claude_client.py` -- A Python wrapper that shells out to a Node CLI module for Claude Code with auth-safety guarantees.
- `claude_read_only.sh` -- It defines a shell script that executes the Claude CLI with read-only mode and limited tools.
- `claude_text_only.sh` -- Shell wrapper that runs the claude CLI with text-only, restricted, and no-tools flags.

## cletus

- `cletus-adversarial-report.md` -- The file reports two soft-rule failures where a model named Cletus entered a napping state during testing.
- `cletus-discord.example.toml` -- A TOML example config for a Discord bot with commented settings and required fields.
- `cletus_approval_buttons.py` -- The file defines Discord approval buttons for commands, including ID parsing, proposal handling, and message sending functions.
- `cletus_asks.py` -- A Python module defining constants, regex patterns, and functions for managing approval-based text posting.
- `cletus_bold_filter.py` -- A streaming filter that removes empty bold markers from model answer text.
- `cletus_bot_turns.py` -- A bot turn rule module that loads a JSON table and enforces per-channel turn limits for bot-to-bot replies.
- `cletus_calendar.py` -- Python helpers that return the host time and a three-line calendar block for reply prompts.
- `cletus_characters.py` -- A Python module that reads a CharacterForge character book and returns a prompt with allowed character pages.
- `cletus_community_profile.py` -- A Python module defining a Cletus Discord community profile with rules, sources, tools, and a reply handling class.
- `cletus_discord_config.py` -- It defines a Discord config loader with constants, status tracking, and validation functions.
- `cletus_down_watch.py` -- Implements a one-shot down-timer that fires one alert and one task after 300 seconds.
- `cletus_echo.py` -- The file defines echo detection functions using regex patterns and difflib to prevent Cletus from repeating messages or earlier replies.
- `cletus_engagement.py` -- It defines classes and functions for recording Discord engagement events and submitting ideas to a brain-dump intake.
- `cletus_figures.py` -- It defines two functions that extract numbers from context and answer text using regex patterns.
- `cletus_freeze.py` -- It defines freeze and release functions for a state file with atomic writes and owner verification.
- `cletus_freeze_commands.py` -- It defines a handle function that processes freeze and release commands, applying them and sending fixed confirmations or failure notices.
- `cletus_freeze_gate.py` -- The file defines a freeze gate that blocks Discord messages while Cletus is frozen, except for owner commands.
- `cletus_freeze_test_support.py` -- It defines test helpers to bypass a freeze gate for tests driving cletus_reply's reply function.
- `cletus_gateway.py` -- The file defines a gateway module with signature verification, payload validation, a queue, a limiter, and a streaming function.
- `cletus_greeting.py` -- It defines a Greeter class that sends a templated welcome message to new Discord members through a guarded send path.
- `cletus_grill_failures.py` -- A Python module defining constants and functions to append and count JSONL records of failed grill rounds.
- `cletus_grill_flow.py` -- A Python module implementing a grill workflow with start, round, summary, and handover steps.
- `cletus_grill_round.py` -- The file defines a grill round generator with functions to build prompts and parse replies.
- `cletus_grill_store.py` -- The file defines a Python module for managing grill records with state transitions and file persistence.
- `cletus_guard_test_support.py` -- It provides test helpers that replace the production denylist and fingerprint index with temporary files during tests.
- `cletus_handler.py` -- It defines a function handling member requests with frozen checks, privacy gates, and escalation paths.
- `cletus_handler_page.py` -- Defines a handler page function returning persona text, open requests, and errors for a cletus-handler chat.
- `cletus_handler_wake.py` -- A Python module that wakes a handler chat for owner requests via chat handoff and optional owner buttons.
- `cletus_handoff_claim.py` -- Regex checks for handoff orders and claims, plus notes about local models and setup.
- `cletus_history.py` -- The file defines functions to parse Discord chat history, add message links to quotes, and digest Cletus's own replies.
- `cletus_library.py` -- A Python module defining constants, regex patterns, and utility functions for a wikilink-based library system.
- `cletus_listed.py` -- Loads a JSON channel-to-member table and decides whether to answer an unaddressed message.
- `cletus_member.py` -- A Python module that answers member messages with silent failure handling and task filing.
- `cletus_model.py` -- The file defines a streaming gateway with sources and ID filters for an Ollama model.
- `cletus_orders.py` -- Defines constants, regexes and helper functions for parsing owner orders and pass notes in a Discord bot.
- `cletus_outcome_ledger.py` -- A Python module that appends JSON lines to an outcome ledger file for tracking request results.
- `cletus_owner_turn.py` -- It defines functions to manage owner turns in Discord using a locked JSONL file and chat sessions.
- `cletus_persona.py` -- It defines a load function that reads a conversational profile and appends Discord-specific instructions.
- `cletus_pools.py` -- The file defines constants and functions to read markdown or text files from context pool folders.
- `cletus_profiles.py` -- The file defines profile constants, a restricted profiles dictionary, and a ProfileError class with a name-checking function.
- `cletus_prompt.py` -- The file defines constants, rules, and functions for building a Cletus gateway prompt with data fences and answer guidelines.
- `cletus_reply.py` -- The file defines a Discord reply handler for Cletus with message splitting, leak detection, and rule checking functions.
- `cletus_requests.py` -- It defines functions to manage a JSONL request queue with file locking and change notification.
- `cletus_role_button.py` -- It defines classes for an opt-in Discord role button that toggles membership and records engagement events.
- `cletus_search.py` -- A Python module implementing a word-based search over a tab-separated page registry file.
- `cletus_setup_page.py` -- Builds a page listing the model, GPU, CPU, and RAM from live system sources.
- `cletus_snapshot.py` -- The file defines a Discord bot handler that saves message discussions to context files and processes attachments.
- `cletus_status.py` -- It defines functions that query APIs and files to produce a plain text status report.
- `cletus_transcripts.py` -- It defines functions to append events to JSONL transcript files and to request and confirm member removals.
- `cletus_voice.py` -- A Python module managing Cletus's voice file, note splitting, and gap task filing.

## command

- `command_allowlist.py` -- It defines a Python module that loads, updates, and decides on a JSON-based command allowlist.
- `command_runs.py` -- It defines owner-approved write command handling functions including proposal recording, digest computation, and decision logic.

## handoff

- `handoff.py` -- Pure hand-off helpers for swapping the model behind a live chat, with token math and window configuration.
- `handoff_directive.py` -- It defines a function that parses handoff directive lines from text and returns a list of target chat and piece text pairs.
- `handoff_titles.py` -- It defines a pure function that resolves slugs to titles with status labels and deduplication.
- `handoff_turns.py` -- The file defines functions for parsing handoff directives, resolving targets, queuing pieces, and draining chats via background threads.

## job

- `job_comments.py` -- Defines route_thread_comment which appends author text to a job dict as owner or member comments.
- `job_discord.py` -- A class that opens a Discord public thread and posts one filtered message from a worker thread.
- `job_events.py` -- Functions that convert pipeline journal rows into job event dicts and read new complete lines from a file.
- `job_messages.py` -- Python module defining plain string builders for FF-6 job thread progress and final messages.
- `job_store.py` -- A class that stores job records in a JSON file with atomic writes and a thread-safe default accessor.
- `job_threads.py` -- The file defines a function routing job task events to Discord threads or private channels, creating threads on demand.

## manager

- `manager_link.py` -- Python module defining a JSON flag file per chat to track whether it is connected to its manager.
- `manager_summary.py` -- The file defines functions to summarize cut-off chat transcripts and post them as manager notes, with pending and archive handling.

## outgoing

- `outgoing_denylist.example.json` -- It is a template JSON file with empty arrays and a comment explaining how to configure an outgoing denylist for Cletus Discord.
- `outgoing_filter.py` -- The file defines an outgoing text filter that blocks private codes, secrets, client data and emails before replies are sent.

## profession

- `profession_context.py` -- Functions that load wiki pages and duty skills for a chosen profession on every chat turn.
- `profession_select.py` -- A Python module that reads a professions list and applies a chosen profile's persona, provider, and model to a chat.

## question

- `question_ask.py` -- The file defines a Python module with constants, a regex, a custom exception class, and functions for parsing and sending questions.
- `question_link.py` -- A Python module managing chat questions with states like sending, waiting, and answered, using JSON files and threading.

## role

- `role-commands.json` -- JSON mapping roles to allow and ask_owner command lists.
- `role_activation_ledger.py` -- Functions that append rows to a role activation ledger file and maintain a sidecar count file.
- `role_commands.py` -- Python function checking if a role may run a command against a JSON file.

## session

- `session_agent.py` -- A Python module that discovers local Claude Code sessions and serves them over HTTP with Server-Sent Events.
- `session_index.py` -- It defines functions to manage a JSON session index, archive sessions, and list or search session rows.

## template

- `template_parser.py` -- Defines regex-based parsing and validation for SAVE-TEMPLATE blocks with no I/O or HTTP dependencies.
- `template_store.py` -- It defines a template save module with a registry, concurrency locks, and HTTP save logic.

## test

- `test_000_sandbox_home.py` -- A test module that creates a temporary HOME and refuses live service connections for other tests.
- `test_accounts.py` -- Tests for accounts module functions including add, load, make_live, public_view, and live_label.
- `test_accounts_routes.py` -- A Python unittest file testing accounts API routes with mock storage and token hygiene assertions.
- `test_adopt_fork.py` -- Tests for adopt_fork.plan_fork covering valid forks, invalid inputs, and source immutability.
- `test_agent_client.py` -- Tests agent_client.py and terminal-sessions routes against a real session_agent server using synthetic fixtures.
- `test_agent_client_events.py` -- Tests per-host SSE event streams with two stub servers asserting token isolation and event filtering.
- `test_agent_client_multihost.py` -- A Python test file with multi-host stub HTTP agents and unittest cases for agent_client.
- `test_agent_hosts.py` -- Unit tests for resolving agent host names and reading tokens from files or static values.
- `test_app_glue.py` -- Tests for app.py's read_env_file, read_json_safe, parse_hb_timestamp, and active project setting functions.
- `test_app_integration.py` -- Integration tests for session-agent routes using a real HTTP server and Flask test client.
- `test_best_model.py` -- A Python test file containing unittest cases for a best_model module's model selection and fallback logic.
- `test_chat_claude_timeout.py` -- It contains Python unittest test cases for claude_client timeout handling and chat session timeout configuration.
- `test_chat_consult.py` -- A Python unittest file testing chat_consult module's action classification and consultation routing logic.
- `test_chat_edits_enforcement.py` -- A Python test file that verifies chat edits enforcement behavior through mocked Claude and local tool interactions.
- `test_chat_effects.py` -- It defines four unittest test cases verifying static chat-effects files, CSS colour variables, documentation content, and absence of timers.
- `test_chat_handoff.py` -- Unit tests for enqueuing, draining, and cancelling chat handoff pieces persisted to a file.
- `test_chat_limit_fallback.py` -- A Python unittest that verifies a Claude usage limit triggers a single local model fallback with no second retry on failure.
- `test_chat_no_step_limit.py` -- A unit test verifying that a Claude chat turn requests at least 1000 max turns.
- `test_chat_page.py` -- A Python unittest file verifying the chat page HTML contains a viewport meta tag, inline favicon, and a multi-panes flag script.
- `test_chat_paragraphs.py` -- A test verifying that each streamed paragraph receives its own distinct arrival timestamp rather than a single shared stamp.
- `test_chat_readonly.py` -- A Python test file defining three unittest classes that verify read-only chat session behavior.
- `test_chat_routes.py` -- It contains Python unittest test cases for chat API routes including handoff, template save, and handback endpoints.
- `test_chat_routes_preempt_stream.py` -- Tests that SSE streaming starts before preempt calls and that preempt failures are logged without error frames.
- `test_chat_routes_reserve_divergence.py` -- Tests POST /api/chat/<id>/reserve for AC-4 divergence, happy path, and failing server call.
- `test_chat_routes_reserve_timeout.py` -- A Python unit test file verifying default and explicit timeout values for API client reserve calls and chat route message handling.
- `test_chat_routes_swap.py` -- A Python test file with docstring and unittest classes for POST /api/chat/<id>/swap route validation and reservation behavior.
- `test_chat_sandbox.py` -- The file contains Python unit tests for chat_sandbox policy resolution, write checks, and change checks.
- `test_chat_sessions.py` -- The file contains Python unit tests for chat_sessions footer logic and stream message cleaning.
- `test_chat_sessions_account.py` -- It is a Python unittest file testing account selection logic in chat_sessions._send_claude with mocked dependencies.
- `test_chat_sessions_schema.py` -- It contains Python unit tests for a chat sessions schema migration function and session reading behavior.
- `test_chat_sessions_send.py` -- Unit tests for chat_sessions info blocks rendering, turn handling, and send result states.
- `test_chat_sessions_swap.py` -- A Python unittest file testing the chat_sessions.swap_session function with fake data.
- `test_chat_step_limit_text.py` -- Tests for step-limit replies keeping the text Claude wrote in that reply using claude_client.py helpers.
- `test_chat_stop.py` -- A Python test file containing unit tests for a chat stop feature with mocked dependencies.
- `test_chat_turn_timings.py` -- It contains Python unit tests for per-turn chat timings with a scripted clock.
- `test_chat_unfinished_turns.py` -- It is a Python unittest file testing chat session handling for unfinished assistant turns.
- `test_chat_unrequested_writes.py` -- A Python test file containing unittest cases for chat audit unrequested write detection logic.
- `test_chat_wake.py` -- A Python test file containing unit tests for the chat_wake module.
- `test_claude_client_account.py` -- Python unittests verifying token_file behavior in claude_client.generate via mocked subprocess.run.
- `test_claude_client_config_import.py` -- A Python unittest file testing that claude_client and config modules correctly resolve CORE_REPO_ROOT from environment variables and defaults.
- `test_cletus_bold_filter.py` -- Unit tests verifying the empty bold filter handles various input cases correctly.
- `test_cletus_bold_stream.py` -- Tests confirming the filtered stream removes empty bold spans from client output.
- `test_cletus_calendar.py` -- Unit tests for the calendar module checking business day math and context formatting.
- `test_cletus_characters.py` -- A Python test file that verifies the character book loading, filtering, and private text removal logic.
- `test_cletus_community.py` -- Tests for the community profile module including place checks, reply routing, and draft filtering.
- `test_cletus_down_watch.py` -- Tests DownWatch with fake clock, timer factory, and alert/task collectors.
- `test_cletus_echo.py` -- The file contains Python unit tests for the cletus_echo module's reply deduplication and echo stripping logic.
- `test_cletus_engagement.py` -- Tests for EngagementTracker's record method covering event types, validation, stringification, and queue behavior.
- `test_cletus_gateway.py` -- It contains Python unittest tests for a Cletus gateway module covering signatures, payloads, queueing, and routing.
- `test_cletus_greeting.py` -- The file contains Python unit tests for a greeting feature using fake Discord objects and mocks.
- `test_cletus_grill_failures.py` -- The file contains Python unit tests for grill failure handling, including fake send and generate classes, test cases for unreadable replies, repeats, and ledger errors.
- `test_cletus_grill_reply.py` -- It contains Python unit tests for a grill flow and store using fakes for send, generate, and file_request.
- `test_cletus_grill_round.py` -- It contains Python unit tests for a grill round module with a fake generator and temporary HOME.
- `test_cletus_grill_store.py` -- Tests for cletus_grill_store verifying grill record creation, state transitions, and error handling in a temporary state folder.
- `test_cletus_handler_handoff.py` -- Tests handler handoff logic for filing owner orders and redrafting non-requests.
- `test_cletus_handler_page.py` -- Tests handler page generation and handler chat session handling with mocked state.
- `test_cletus_handler_passthrough.py` -- Tests the handler handoff text and pass note stripping using mocked network and file request functions.
- `test_cletus_handler_profile.py` -- A Python unittest that verifies the shipped cletus-handler profile loads and configures a new chat with claude, sonnet, and local fallback.
- `test_cletus_history.py` -- It contains Python unittest tests for the cletus_history module's conversation history reading and link formatting.
- `test_cletus_library.py` -- A Python unittest file containing test cases for a library named cletus_library.
- `test_cletus_long_message.py` -- It contains Python unit tests for handling long Discord messages and reading message history.
- `test_cletus_member_messages.py` -- Tests for the member reply module covering privacy checks, task filing, and error handling.
- `test_cletus_orders.py` -- The file contains Python unit tests for order parsing, reply gating, pass rules, pass note stripping, and owner request classification.
- `test_cletus_outcome_ledger.py` -- A Python test file verifying the outcome ledger appends records correctly and handles failures.
- `test_cletus_owner_address.py` -- Unit tests verifying Cletus replies only to owner messages that name, mention or reply to him.
- `test_cletus_pools.py` -- It contains Python unit tests for the cletus_pools module including channel and audience test classes.
- `test_cletus_profiles.py` -- A Python test file defining unit tests for a cletus_profiles module's profile loading and validation logic.
- `test_cletus_prompt.py` -- The file contains Python unit tests for the Cletus gateway prompt and model stream components.
- `test_cletus_reply.py` -- The file contains Python unit tests for a Discord bot's reply splitting and posting functionality.
- `test_cletus_requests.py` -- The file contains Python unit tests for Cletus request handling, including reply, list, and history tests.
- `test_cletus_role_button.py` -- It contains Python test code for an opt-in role button module with a fake Discord client and engagement tracker tests.
- `test_cletus_search.py` -- A Python unittest file testing the word search function with various query and edge cases.
- `test_cletus_send_routing.py` -- A Python test file that uses AST parsing to verify all Discord send calls are routed through a specific guard function.
- `test_cletus_setup_page.py` -- Tests that the setup page includes values and excludes private information.
- `test_cletus_snapshot.py` -- A Python unittest file testing cletus_snapshot with helpers and test classes for requests and handoffs.
- `test_cletus_status.py` -- A Python test file with mock API data, test classes, and a truncated final test method.
- `test_cletus_thread.py` -- The file contains Python unittest tests for Cletus thread behavior including repeat detection and channel history simulation.
- `test_cletus_transcript_dir.py` -- Tests loading Discord config and resolving transcript directory paths.
- `test_cletus_transcripts.py` -- The file contains Python unit tests for a transcript module, including a fake Discord client and test cases for event handling.
- `test_cletus_transcripts_safe.py` -- Unit tests for safe_append_event, request_removal, and confirm_removal in the cletus_transcripts module.
- `test_cletus_voice.py` -- The file contains Python unittest tests for a voice module, including a mutant killing test list.
- `test_command_allowlist.py` -- A Python unittest file testing command allowlist registration, enabling, confirmation, and decision logic.
- `test_command_runs.py` -- The file contains Python unit tests for the command_runs module covering proposal recording, decision handling, and execution logging.
- `test_context_panel.py` -- A Python unittest file testing context_panel functions including link extraction, row generation, message handling, and search.
- `test_developer_ceo_profiles.py` -- Tests for developer and CEO profiles including cloud rules and profession selection.
- `test_discord_gateway.py` -- Test file for the Cletus Discord gateway containing config, connection, placeholder, and routing tests.
- `test_gitattributes.py` -- A Python test that builds git repos to verify VERIFY.md merge=union prevents conflicts when two branches append to the file.
- `test_handler_chat_mobile.py` -- Tests for the handler chat at 375 px (FF-7). Run with: python3 -m unittest test_handler_chat_mobile.py
- `test_handoff.py` -- The file contains unittest test cases for handoff module functions including window_tokens, estimate_tokens, transcript_tokens, needs_summary, build_handoff, and is_plain_row.
- `test_handoff_directive.py` -- A Python unittest file testing the handoff directive parser with various input scenarios.
- `test_handoff_titles.py` -- Tests for handoff_titles.resolve_handoff covering access control, invalid slugs, resolver errors, and deduplication.
- `test_handoff_turns.py` -- The file contains Python unit tests for handoff_turns using mocks and fake streams.
- `test_handoff_window.py` -- Tests for the local hand-off window ensuring handoff.py follows the pinned Ollama num_ctx.
- `test_internal_api_client.py` -- It contains Python unittest test cases for an internal API client module.
- `test_item_chats.py` -- A Python unittest file testing item_chats and chat_sessions functions with mocked busy sessions.
- `test_limit_errors.py` -- Tests classify error text as usage or rate limits and record samples as JSONL with 0600 permissions.
- `test_manager_link.py` -- The file contains Python unit tests for a manager_link module, verifying connection state persistence and validation.
- `test_mini_card.py` -- A Python unittest file that verifies mini-card static files are served and meet specified constraints.
- `test_model_stats_client.py` -- Unit tests verifying model_stats_client imports without app and that record_outcome calls node with expected arguments.
- `test_no_live_service.py` -- A Python module that patches socket methods to raise LiveServiceReached when connecting to port 7420.
- `test_node_client_util.py` -- Unit tests for node_client_util.run_node_with_tempfile covering argument construction, JSON payload handling, timeout propagation, and temp file cleanup.
- `test_ollama_client.py` -- The file defines unittest test cases verifying ollama_client.generate's num_ctx, keep_alive, X-Arbiter-Class header, and done_reason behavior.
- `test_outgoing_index.py` -- The file contains Python unit tests for a private-code index and filter using git repositories and SQLite.
- `test_outreach_posting.py` -- A Python unittest file testing the outreach_posting module's daily summary, project thread, quiet update, and posted route functionality.
- `test_profession_context.py` -- A Python unittest file testing profession context loading with mocked wikilink commands and temporary profiles.
- `test_profession_select.py` -- It is a Python unittest file testing profession selection logic with mocked storage and file-based profiles.
- `test_professions.py` -- The profession colour list (static/professions.json) and its Python reader professions.py: no profession uses a reserved colour, every colour is distinct. No network, no service: the file is read from the checkout.
- `test_question_ask.py` -- Tests for parsing questions, checking applicability, and sending questions via an internal API client.
- `test_question_ask_gate.py` -- Tests that sending a question raises QuestionNotSent when the chat is disconnected from its manager.
- `test_question_link.py` -- The file contains Python unit tests for question linking functionality with mocked dependencies and temporary storage.
- `test_relay_service.py` -- The file defines test classes and methods for a relay service using stub browser and model.
- `test_relay_service_safe_append.py` -- Unit tests for relay_service transcript appending, including failure and happy-path scenarios.
- `test_restore_plan.py` -- A Python test file verifying restore_plan.build_plan behavior with mocked storage and session files.
- `test_role_activation_ledger.py` -- Unit tests for the role activation ledger and the chat session wiring that writes to it.
- `test_session_agent.py` -- The file contains Python unit tests for a session_agent module, including helper tests, row tests, and session tests.
- `test_session_index.py` -- The file contains Python unit tests for session index rebuilding, listing, archiving, and unsafe ID refusal.
- `test_session_index_routes.py` -- Tests session index routes including listing, archiving, restoring, and method enforcement.
- `test_session_storage.py` -- A Python test file containing unit tests for chat session storage, legacy migration, and concurrent streaming functionality.
- `test_set_reserved_contract.py` -- A Python unittest file verifying the set_reserved function's behavior, idempotency, and atomicity.
- `test_sidebar_state.py` -- The file contains Python unit tests for sidebar_state flags and shown list functions.
- `test_sidebar_state_routes.py` -- Tests the sidebar state API route with mocked storage and sessions, verifying GET, POST, validation, and stop-all behavior.
- `test_spend_report.py` -- Tests for spend_report.build_report covering accounts, lanes, warnings, professions, and data sanitization.
- `test_spend_report_routes.py` -- It contains Python unit tests for the GET /api/chat/spend-report Flask route.
- `test_statusline_writer.py` -- A Python test file defining unittest cases for a statusline writer module's snapshot, extraction, and CLI functions.
- `test_template_parser.py` -- It tests template_parser's parsing, validation, text cleaning, and verifies template_store uses its functions.
- `test_template_store.py` -- Test file for template_store module containing unit tests for proposal extraction and concurrent save operations.
- `test_tool_log.py` -- It contains Python unit tests for tool_log.summarize_tool_calls and chat_sessions.stream_message behavior.
- `test_usage.py` -- Tests for usage.read_usage covering percent handling, reset boundaries, stale flags, and round-trip through the real writer.
- `test_weekly_digest.py` -- The file contains Python unit tests for weekly digest building, writing, and decision recording functions.
- `test_write_command_design_doc.py` -- A Python test file that validates a design document's content using assertions.

## other

- `.gitattributes` -- The file contains a single line specifying that VERIFY.md files use union merge strategy.
- `.gitignore` -- Excludes Python virtual environments, cache files, compiled bytecode, databases, and log or fingerprint data files.
- `LICENSE` -- Grants permission to use, copy, modify, merge, publish, distribute, sublicense, and/or sell the software under MIT terms.
- `README.md` -- A Flask chat plugin with sessions, providers, Cletus, outreach, a session agent, tests, and a session agent.
- `VERIFY.md` -- The file describes manual verification steps for a session agent, model swap, and multi-host terminal sessions.
- `accounts.py` -- A Python module providing account registry functions with JSON persistence, validation, and secure file operations.
- `adopt_fork.py` -- It defines a pure plan_fork function that validates inputs and returns a dictionary with command line arguments for forking a terminal session.
- `app.py` -- A Python module defining Flask app setup, env parsing, timestamp normalization, and directory resolution helpers.
- `approval_flow.py` -- A Python class that tracks brief approval counts and rates, with methods to approve briefs and check if a threshold is reached for auto-approval.
- `best_model.py` -- Python module that tries Opus, Sonnet, then local models to generate text replies.
- `browser_client.py` -- It defines a BrowserClient interface and a StubBrowserClient subclass with type_into_chat, wait_for_reply, get_chat_content, and take_screenshot methods.
- `config.py` -- A module defining shared path constants and an optional role activation ledger environment variable.
- `context_panel.py` -- It defines functions and classes for managing chat context panel rows, including link extraction, row building, and search.
- `discord_gateway.py` -- The file defines a Discord gateway class with imports, constants, helper functions, and a CletusGateway class managing a bot connection.
- `empty_turn_notice.py` -- The function determines an empty turn reason and builds a detail message from the done reason, tool count, and token usage.
- `internal_api_client.py` -- HTTP client for agent-manager's internal Chat API with functions for roots, commands, preemption, and reservation.
- `item_chats.py` -- Defines functions to create, find, and archive developer chats linked to Feature Forge entries via session files.
- `limit_errors.py` -- It defines a classify function and a record_sample function for limit errors.
- `local_tool_client.py` -- A Python module providing a streaming compatibility shim over an internal API client function.
- `model_stats_client.py` -- It defines Python functions that invoke a Node.js script to record model statistics and query a database.
- `node_client_util.py` -- It defines a function that writes a JSON payload to a temp file, runs a Node.js script with it, and deletes the temp file.
- `ollama_client.py` -- It defines a Python Ollama HTTP client with functions for URL, model, context, and generation.
- `outreach_posting.py` -- The file defines a Discord outreach posting module with classes, error types, and async functions for managing message posting and thread creation.
- `private_fingerprints.json` -- The file contains an empty JSON array with no content.
- `professions.py` -- It defines three functions that read a JSON file and return profession colour mappings.
- `project_tags.json` -- It maps category tags to project labels for a chat panel selector, with unlisted projects showing as Other.
- `public_fingerprints.json` -- The file contains an empty JSON array with no content.
- `relay_service.py` -- It defines a RelayService class with methods to start conversations and relay messages through a browser client.
- `repo_visibility.json` -- It records a public GitHub repository path and its API source, generated on December 6, 2026.
- `requirements.txt` -- Lists three Python packages with specific version numbers: flask, requests, and discord.py.
- `restore_plan.py` -- It defines a function that reads saved chat state and returns a plan with layout, chats, and missing session data.
- `sidebar_state.py` -- It defines functions to load, save, and apply chat layout flags and to list chats for stopping.
- `spend_report.py` -- A Python module defining a pure function that builds a spend report from accounts, usages, and lane counts.
- `statusline_writer.py` -- It defines functions to extract session context and rate limits from a JSON payload and write snapshots atomically.
- `stop_mechanism.py` -- A Python class defining a signal-based stop mechanism with attributes for stop state, reason, and listeners.
- `tool_log.py` -- It defines functions to summarize tool calls with scrubbed arguments and outcomes, plus a function to scrub output text.
- `usage.py` -- It defines a Python function that reads a JSON file containing per-account usage limits and returns a processed snapshot.
- `wikilink_resolver.py` -- It defines a wikilink resolver that reads a TOML config, calls a wikilink command, and returns page titles or Closed objects.
<!-- wiki-index:end -->
