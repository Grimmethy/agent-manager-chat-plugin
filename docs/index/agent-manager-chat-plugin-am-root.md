# agent-manager-chat-plugin-am: root folder

<!-- wiki-index:start -->
Back to the [[doc/index/agent-manager-chat-plugin-am|repo map]].

## agent

- `agent_client.py` -- It defines a Python client that queries session agent hosts for terminal sessions, deduplicates empty results, and cleans up stale zero-turn sessions.
- `agent_hosts.py` -- Defines Host namedtuple and functions to parse AGENT_MANAGER_SESSION_AGENT_URLS or AGENT_MANAGER_SESSION_AGENT_URL environment variables.

## build

- `build_fingerprints.py` -- It defines a Python script that generates private and public fingerprint JSON files from a repo visibility input.
- `build_outgoing_fingerprints.py` -- It defines a Python script that builds a SQLite index of sliding-window hashes from private git repositories.
- `build_repo_index.py` -- A Python script that builds a JSON index of GitHub repository visibility for local git checkouts.

## chat

- `chat_audit.py` -- It defines regex patterns, constants, and functions to audit chat tool usage and behavioral violations.
- `chat_consult.py` -- The file defines a module that routes conversational requests to professions using keyword matching tables.
- `chat_sandbox.py` -- It defines chat sandbox policy functions for deciding write permissions and change routes based on edit modes.
- `chat_sessions.py` -- A Python module defining chat session constants, imports, and a docstring explaining the chat panel's design and behavior.

## claude

- `claude_client.py` -- A Python wrapper that shells out to a Node.js CLI module for Claude Code, passing a JSON request file.
- `claude_read_only.sh` -- It defines a shell script that executes the Claude CLI with read-only mode and limited tools.

## cletus

- `cletus-adversarial-report.md` -- The file reports two soft-rule failures where a model named Cletus entered a napping state during testing.
- `cletus-discord.example.toml` -- A TOML template for cletus-discord configuration with Discord settings, pools, and optional character book sections.
- `cletus_characters.py` -- A Python module that fetches and filters character book entries from a URL for use in prompts.
- `cletus_community_profile.py` -- A Python module defining a Cletus community profile with rules, sources, tools, and a class for handling Discord messages.
- `cletus_discord_config.py` -- It defines a Discord config loader that reads TOML settings and a token file, validates them, and exposes a connection status.
- `cletus_engagement.py` -- The file defines engagement tracking and brain-dump intake classes for processing Discord member messages.
- `cletus_figures.py` -- It defines two functions that extract numbers from context and answer text using regex patterns.
- `cletus_freeze.py` -- It defines freeze and release functions for a state file with atomic writes and owner verification.
- `cletus_freeze_commands.py` -- It defines a handle function that processes freeze and release commands, applying them and sending fixed confirmations or failure notices.
- `cletus_freeze_gate.py` -- The file defines a freeze gate that blocks Discord messages while Cletus is frozen, except for owner commands.
- `cletus_freeze_test_support.py` -- It defines test helpers to bypass a freeze gate for tests driving cletus_reply's reply function.
- `cletus_gateway.py` -- The file defines a gateway module with signature verification, payload validation, a queue, a limiter, and a streaming function.
- `cletus_greeting.py` -- It defines a Greeter class that sends a templated welcome message to new Discord members through a guarded send path.
- `cletus_guard_test_support.py` -- It provides test helpers that replace the production denylist and fingerprint index with temporary files during tests.
- `cletus_history.py` -- Formats previous Discord messages into a history block for Cletus, adding links to quoted text.
- `cletus_library.py` -- It defines a Python library wrapper that indexes wikilink pages and opens requested ones for a chat model.
- `cletus_member.py` -- A Python function that answers a member message using injected dependencies, with silent failure handling and task filing.
- `cletus_model.py` -- The file defines a streaming gateway with sources and ID filters, price-basis rewrites, and a truncated function.
- `cletus_orders.py` -- Identifies owner orders in Discord messages, strips pass markers, and extracts the requested action.
- `cletus_persona.py` -- It defines a load function that reads a conversational profile and appends Discord-specific instructions.
- `cletus_pools.py` -- The file defines constants and functions to read markdown or text files from context pool folders.
- `cletus_profiles.py` -- The file defines profile constants, a restricted profiles dictionary, and a ProfileError class with a name-checking function.
- `cletus_prompt.py` -- The file defines constants, rules, and functions for building a system prompt with a data fence and hard rules.
- `cletus_reply.py` -- The file defines Discord reply handling functions including leak checks, rule checks, member resolution, and a ping command parser.
- `cletus_requests.py` -- Manages a JSONL request queue for a handler, using inotify to wake it when new requests arrive.
- `cletus_role_button.py` -- It defines classes for an opt-in Discord role button that toggles membership and records engagement events.
- `cletus_snapshot.py` -- The file defines a !handoff command handler that saves Discord discussions to context files.
- `cletus_status.py` -- It defines functions that query APIs and files to produce a plain text status report.
- `cletus_transcripts.py` -- It defines functions to append, read, and clear JSONL transcript files for conversation threads.
- `cletus_voice.py` -- It defines functions to load, edit, and file voice notes for a Discord bot named Cletus.

## command

- `command_allowlist.py` -- It defines a Python module that loads, updates, and decides on a JSON-based command allowlist.
- `command_runs.py` -- It defines functions to manage command proposals, decisions, and executions on a chat transcript session dictionary.

## handoff

- `handoff.py` -- It defines handoff helpers for swapping the model behind a live chat, including token estimation and transcript summarization.
- `handoff_titles.py` -- It defines a pure function that resolves slugs to titles with status labels and deduplication.

## outgoing

- `outgoing_denylist.example.json` -- It is a template JSON file with empty arrays and a comment explaining how to configure an outgoing denylist for Cletus Discord.
- `outgoing_filter.py` -- The file defines an outgoing text filter that blocks private codes, secrets, client data and emails before replies are sent.

## profession

- `profession_context.py` -- It defines a function that loads wiki pages for a chosen profession and returns context text with a note for any problems.
- `profession_select.py` -- The file defines functions to read profession options, list available skills, and choose a profession based on a profile.

## question

- `question_ask.py` -- The file defines functions to parse questions from chat replies and send them to a dashboard API.
- `question_link.py` -- A Python module managing chat questions with states, file saving, and threading for delivery coordination.

## session

- `session_agent.py` -- A Python module that discovers local Claude Code sessions and serves them over HTTP with Server-Sent Events.
- `session_index.py` -- It defines functions to manage a JSON session index, archive sessions, and list or search session rows.

## test

- `test_accounts.py` -- Tests for accounts module functions including add, load, make_live, public_view, and live_label.
- `test_accounts_routes.py` -- A Python unittest file testing accounts API routes with mock storage and token hygiene assertions.
- `test_adopt_fork.py` -- Tests for adopt_fork.plan_fork covering valid forks, invalid inputs, and source immutability.
- `test_agent_client.py` -- Tests agent_client.py and terminal-sessions routes against a real session_agent server using synthetic fixtures.
- `test_agent_client_events.py` -- Tests per-host SSE event streams with two stub servers asserting token isolation and event filtering.
- `test_agent_client_multihost.py` -- A Python test file with multi-host stub HTTP agents and unittest cases for agent_client.
- `test_app_glue.py` -- Tests for app.py's read_env_file, read_json_safe, parse_hb_timestamp, and active project setting functions.
- `test_app_integration.py` -- Integration tests for session-agent routes using a real HTTP server and Flask test client.
- `test_chat_claude_timeout.py` -- Tests for Chat Claude timeout handling, mocking subprocess and generate to verify timeout propagation and error messages.
- `test_chat_consult.py` -- A Python unittest file testing chat_consult module's action classification and consultation routing logic.
- `test_chat_edits_enforcement.py` -- A Python test file that verifies chat edits enforcement behavior through mocked Claude and local tool interactions.
- `test_chat_effects.py` -- It defines four unittest test cases verifying static chat-effects files, CSS colour variables, documentation content, and absence of timers.
- `test_chat_page.py` -- A Python unittest file verifying the chat page HTML contains a viewport meta tag, inline favicon, and a multi-panes flag script.
- `test_chat_paragraphs.py` -- A test verifying that each streamed paragraph receives its own distinct arrival timestamp rather than a single shared stamp.
- `test_chat_readonly.py` -- A Python test file defining three unittest classes that verify read-only chat session behavior.
- `test_chat_routes.py` -- A Python test file containing three test classes for chat route endpoints with mocked session storage and streaming.
- `test_chat_routes_preempt_stream.py` -- A Python unittest file testing SSE streaming ordering and preempt behavior for a chat API endpoint.
- `test_chat_routes_reserve_divergence.py` -- Tests POST /api/chat/<id>/reserve for AC-4 divergence, happy path, and failing server call.
- `test_chat_routes_reserve_timeout.py` -- A Python unit test file verifying default and explicit timeout values for API client reserve calls and chat route message handling.
- `test_chat_routes_swap.py` -- The file contains Python unittest tests for a chat swap API endpoint with mocked dependencies.
- `test_chat_sandbox.py` -- The file contains Python unit tests for chat_sandbox policy resolution, write checks, and change checks.
- `test_chat_sessions.py` -- The file contains Python unit tests for chat_sessions footer logic and stream message cleaning.
- `test_chat_sessions_account.py` -- It is a Python unittest file testing account selection logic in chat_sessions._send_claude with mocked dependencies.
- `test_chat_sessions_schema.py` -- It contains Python unit tests for a chat sessions schema migration function and session reading behavior.
- `test_chat_sessions_swap.py` -- A Python unittest file testing the chat_sessions.swap_session function with fake data.
- `test_chat_stop.py` -- It tests POST /api/chat/<id>/stop and the stop check in the message stream using faked chat_sessions.stream_message and internal_api_client.preempt.
- `test_chat_turn_timings.py` -- It contains Python unit tests for per-turn chat timings with a scripted clock.
- `test_chat_unfinished_turns.py` -- A Python test file containing unit tests for handling unfinished chat turns in a chat sessions module.
- `test_chat_unrequested_writes.py` -- A Python test file containing unittest cases for chat audit unrequested write detection logic.
- `test_claude_client_account.py` -- Tests claude_client.generate's token_file parameter behavior using mocked subprocess calls.
- `test_claude_client_config_import.py` -- A Python unittest file testing that claude_client and config modules correctly resolve CORE_REPO_ROOT from environment variables and defaults.
- `test_cletus_characters.py` -- Python unittest file testing character book loading, page formatting, and configuration validation.
- `test_cletus_community.py` -- Tests for the Cletus community profile covering shape, place, reply routing, fake client, and draft filter queue release.
- `test_cletus_engagement.py` -- It contains Python unit tests for an engagement tracker and brain dump intake system.
- `test_cletus_gateway.py` -- A Python test file with docstring, imports, helpers, and unittest classes for signature, payload, queue, preempt, and route verification.
- `test_cletus_greeting.py` -- A Python test file containing unit tests for a Discord greeting plugin using fake channels and guilds.
- `test_cletus_history.py` -- Unit tests for the Cletus history module covering message ordering, quoting, and reply generation.
- `test_cletus_library.py` -- A Python unittest file testing a library with a fake wikilink command and various scenarios.
- `test_cletus_member_messages.py` -- Tests for cletus_member.answer_member covering happy path, privacy failures, generate errors, and task filing errors.
- `test_cletus_orders.py` -- Unit tests for order parsing, reply gating, pass rules, and pass note stripping in the cletus_orders module.
- `test_cletus_pools.py` -- A Python unittest file testing Cletus's context pools with mocked handlers and channels.
- `test_cletus_profiles.py` -- The file defines unit tests for a cletus_profiles module, covering profile loading, validation, and session offers.
- `test_cletus_prompt.py` -- A Python unittest file testing the Cletus gateway prompt and model stream with mocked Ollama calls.
- `test_cletus_reply.py` -- Unit tests for Cletus's Discord reply module covering message handling, filtering, and error scenarios.
- `test_cletus_requests.py` -- The file contains Python unit tests for the cletus_requests module, covering request handling, list management, and history reading.
- `test_cletus_role_button.py` -- The file contains Python unit tests for an opt-in role button module using a stubbed Discord client.
- `test_cletus_snapshot.py` -- A Python test file defining test cases for a snapshot module using unittest.
- `test_cletus_status.py` -- A Python unittest file testing the cletus_status module's busy lanes, lane free, waiting on owner, merged today, and report functions.
- `test_cletus_transcripts.py` -- A Python test file with unittest cases validating transcript append, read, clear, and validation functions.
- `test_cletus_voice.py` -- A Python unittest file testing the cletus_voice module's voice file handling and gap filing logic.
- `test_command_allowlist.py` -- A Python unittest file testing command allowlist registration, enabling, confirmation, and decision logic.
- `test_command_runs.py` -- The file contains Python unit tests for command proposal recording, decision handling, and execution logging.
- `test_context_panel.py` -- A Python unittest file testing context_panel functions including link extraction, row generation, message handling, and search.
- `test_developer_ceo_profiles.py` -- A Python unittest file testing developer and CEO profile loading, persona resolution, and cloud rule behavior.
- `test_discord_gateway.py` -- It contains Python unittest test cases for a Discord gateway module.
- `test_gitattributes.py` -- A Python test that builds git repos to verify VERIFY.md merge=union prevents conflicts when two branches append to the file.
- `test_handoff.py` -- It contains unittest test cases for handoff.py functions including window_tokens, estimate_tokens, transcript_tokens, needs_summary, and build_handoff.
- `test_handoff_titles.py` -- Tests for handoff_titles.resolve_handoff covering access control, invalid slugs, resolver errors, and deduplication.
- `test_internal_api_client.py` -- It contains Python unittest test cases for an internal API client module.
- `test_limit_errors.py` -- Tests classify error text as usage or rate limits and record samples as JSONL with 0600 permissions.
- `test_mini_card.py` -- A Python unittest file verifying static mini card files, their imports, palette usage, dimensions, and absence of timers.
- `test_no_live_service.py` -- A Python module that patches socket methods to raise LiveServiceReached when connecting to port 7420.
- `test_node_client_util.py` -- Unit tests for node_client_util.run_node_with_tempfile covering argument construction, JSON payload handling, timeout propagation, and temp file cleanup.
- `test_ollama_client.py` -- Tests verify ollama_client.generate uses pinned num_ctx, never-expiring keep_alive, and an X-Arbiter-Class header.
- `test_outgoing_index.py` -- A Python unittest file testing private code indexing and secret detection in outgoing filter modules.
- `test_outreach_posting.py` -- A Python unittest file testing the outreach_posting module's daily summary, project thread, quiet update, and posted route functionality.
- `test_profession_context.py` -- A Python unittest file testing profession context loading with mocked wikilink commands and temporary profiles.
- `test_profession_select.py` -- A Python unittest file testing profession selection logic with mocked storage and static profile data.
- `test_professions.py` -- It is a Python unittest file verifying profession colour distinctness and static file serving.
- `test_question_ask.py` -- Tests for parsing questions, checking applicability, and sending questions via an internal API client.
- `test_question_link.py` -- A Python test file importing modules and defining test classes with setUp methods and test methods.
- `test_relay_service.py` -- The file contains Python tests for a relay service using stub browser and model components.
- `test_restore_plan.py` -- A Python test file verifying restore_plan.build_plan behavior with mocked storage and session files.
- `test_session_agent.py` -- The file contains Python unit tests for a session_agent module, including helper tests, row tests, and session tests.
- `test_session_index.py` -- The file contains Python unit tests for session index rebuilding, listing, archiving, and unsafe ID refusal.
- `test_session_index_routes.py` -- Tests session index routes including listing, archiving, restoring, and method enforcement.
- `test_session_storage.py` -- A Python test file containing unit tests for chat session storage, legacy migration, and concurrent streaming functionality.
- `test_set_reserved_contract.py` -- A Python unittest file verifying the set_reserved function's behavior, idempotency, and atomicity.
- `test_sidebar_state.py` -- Tests for sidebar_state flags, shown list, and stop all list using temporary folders.
- `test_sidebar_state_routes.py` -- Tests the sidebar state API route with mocked storage and sessions, verifying GET, POST, validation, and stop-all behavior.
- `test_spend_report.py` -- Tests for spend_report.build_report covering accounts, lanes, warnings, professions, and data sanitization.
- `test_spend_report_routes.py` -- It contains Python unit tests for the GET /api/chat/spend-report Flask route.
- `test_statusline_writer.py` -- A Python test file defining unittest cases for a statusline writer module's snapshot, extraction, and CLI functions.
- `test_template_store.py` -- Tests for template_store extract_proposals and save_proposal functions with mocked HTTP responses.
- `test_tool_log.py` -- It contains Python unit tests for tool_log.summarize_tool_calls and chat_sessions.stream_message behavior.
- `test_usage.py` -- Tests for usage.read_usage covering percent handling, reset boundaries, stale flags, and round-trip through the real writer.
- `test_weekly_digest.py` -- It contains Python unit tests for weekly digest building, writing, and decision recording functions.
- `test_write_command_design_doc.py` -- A Python test file that validates a design document's content using assertions.

## other

- `.gitattributes` -- The file contains a single line specifying that VERIFY.md files use union merge strategy.
- `.gitignore` -- Excludes Python virtual environments, cache files, compiled bytecode, databases, and log or fingerprint data files.
- `README.md` -- It describes a Flask chat plugin with sessions, providers, accounts, terminal sessions, Cletus, and outreach posting.
- `VERIFY.md` -- The file describes manual verification steps for a session agent, model swap, and multi-host terminal sessions.
- `accounts.py` -- A Python module providing account registry functions with JSON persistence, validation, and secure file operations.
- `adopt_fork.py` -- It defines a pure plan_fork function that validates inputs and returns a dictionary with command line arguments for forking a terminal session.
- `app.py` -- A Python module defining Flask routes, state directory setup, and helper functions for an agent-manager chat plugin.
- `approval_flow.py` -- A Python class that tracks brief approval counts and rates, with methods to approve briefs and check if a threshold is reached for auto-approval.
- `browser_client.py` -- It defines a BrowserClient interface and a StubBrowserClient subclass with type_into_chat, wait_for_reply, get_chat_content, and take_screenshot methods.
- `config.py` -- Defines a shared path constant CORE_REPO_ROOT resolved from an environment variable or default media path.
- `context_panel.py` -- It defines functions and classes for managing chat context panel rows, including link extraction, row building, and search.
- `discord_gateway.py` -- A Discord gateway module with a CletusGateway class, event handling, client building, and background startup.
- `empty_turn_notice.py` -- The function determines an empty turn reason and builds a detail message from the done reason, tool count, and token usage.
- `internal_api_client.py` -- It defines an HTTP client for an internal Chat API with functions for roots, commands, preemption, reservation, and streaming.
- `limit_errors.py` -- It defines a classify function and a record_sample function for limit errors.
- `local_tool_client.py` -- A Python module providing a streaming compatibility shim over an internal API client function.
- `model_stats_client.py` -- It defines Python functions that invoke a Node.js script to record model statistics and query a database.
- `node_client_util.py` -- It defines a function that writes a JSON payload to a temp file, runs a Node.js script with it, and deletes the temp file.
- `ollama_client.py` -- It defines a Python Ollama HTTP client with environment-based configuration and a generate function.
- `outreach_posting.py` -- The file defines a Discord outreach posting module with classes, error types, and async functions for managing message posting and thread creation.
- `private_fingerprints.json` -- The file contains an empty JSON array with no content.
- `professions.py` -- It defines three functions that read a JSON file and return profession colour mappings.
- `project_tags.json` -- It maps category tags to project labels for a chat panel selector, with unlisted projects showing as Other.
- `public_fingerprints.json` -- The file contains an empty JSON array with no content.
- `relay_service.py` -- The file defines a RelayService class that orchestrates Cletus-Araya conversations through a browser client.
- `repo_visibility.json` -- It records a public GitHub repository path and its API source, generated on December 6, 2026.
- `requirements.txt` -- Lists three Python packages with specific version numbers: flask, requests, and discord.py.
- `restore_plan.py` -- It defines a function that reads saved chat state and returns a plan with layout, chats, and missing session data.
- `sidebar_state.py` -- It defines functions to load, save, and apply chat layout flags and to list chats for stopping.
- `spend_report.py` -- A Python module defining a pure function that builds a spend report from accounts, usages, and lane counts.
- `statusline_writer.py` -- It defines functions to extract session context and rate limits from a JSON payload and write snapshots atomically.
- `stop_mechanism.py` -- A Python class defining a signal-based stop mechanism with attributes for stop state, reason, and listeners.
- `template_store.py` -- It defines a Python module that parses SAVE-TEMPLATE blocks and saves them to a remote API.
- `tool_log.py` -- It defines functions to summarize tool calls with scrubbed arguments and outcomes, plus a function to scrub output text.
- `usage.py` -- It defines a Python function that reads a JSON file containing per-account usage limits and returns a processed snapshot.
- `wikilink_resolver.py` -- It defines a wikilink resolver that reads a TOML config, calls a wikilink command, and returns page titles or Closed objects.

## Binary or data files

- `./` -- 1 binary or data file in this folder
<!-- wiki-index:end -->
