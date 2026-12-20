# Codebase Map

Where each file of agent-manager-chat-plugin-am is, and what it is for. Written once by the wiki index from git's file list; add or correct
rows by hand. The last column of each table, Context, holds wiki links only.

## Section 1 — root folder

| File | What it is for | Context |
|---|---|---|
| `agent_client.py` | It defines a Python client that queries session agent hosts for terminal sessions, deduplicates empty results, and cleans up stale zero-turn sessions. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `agent_hosts.py` | Defines Host namedtuple and functions to parse AGENT_MANAGER_SESSION_AGENT_URLS or AGENT_MANAGER_SESSION_AGENT_URL environment variables. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `build_fingerprints.py` | It defines a Python script that generates private and public fingerprint JSON files from a repo visibility input. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `build_outgoing_fingerprints.py` | It defines a Python script that builds a SQLite index of sliding-window hashes from private git repositories. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `build_repo_index.py` | A Python script that builds a JSON index of GitHub repository visibility for local git checkouts. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `chat_audit.py` | It defines regex patterns, constants, and functions to audit chat tool usage and behavioral violations. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `chat_consult.py` | The file defines a module that routes conversational requests to professions using keyword matching tables. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `chat_sandbox.py` | It defines chat sandbox policy functions for deciding write permissions and change routes based on edit modes. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `chat_sessions.py` | A Python module defining chat session constants, imports, and a docstring explaining the chat panel's design and behavior. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `claude_client.py` | A Python wrapper that shells out to a Node.js CLI module for Claude Code, passing a JSON request file. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `claude_read_only.sh` | It defines a shell script that executes the Claude CLI with read-only mode and limited tools. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `cletus-adversarial-report.md` | The file reports two soft-rule failures where a model named Cletus entered a napping state during testing. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `cletus-discord.example.toml` | A TOML template for cletus-discord configuration with Discord settings, pools, and optional character book sections. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `cletus_characters.py` | A Python module that fetches and filters character book entries from a URL for use in prompts. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `cletus_community_profile.py` | A Python module defining a Cletus community profile with rules, sources, tools, and a class for handling Discord messages. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `cletus_discord_config.py` | It defines a Discord config loader that reads TOML settings and a token file, validates them, and exposes a connection status. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `cletus_engagement.py` | The file defines engagement tracking and brain-dump intake classes for processing Discord member messages. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `cletus_figures.py` | It defines two functions that extract numbers from context and answer text using regex patterns. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `cletus_freeze.py` | It defines freeze and release functions for a state file with atomic writes and owner verification. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `cletus_freeze_commands.py` | It defines a handle function that processes freeze and release commands, applying them and sending fixed confirmations or failure notices. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `cletus_freeze_gate.py` | The file defines a freeze gate that blocks Discord messages while Cletus is frozen, except for owner commands. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `cletus_freeze_test_support.py` | It defines test helpers to bypass a freeze gate for tests driving cletus_reply's reply function. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `cletus_gateway.py` | The file defines a gateway module with signature verification, payload validation, a queue, a limiter, and a streaming function. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `cletus_greeting.py` | It defines a Greeter class that sends a templated welcome message to new Discord members through a guarded send path. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `cletus_guard_test_support.py` | It provides test helpers that replace the production denylist and fingerprint index with temporary files during tests. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `cletus_history.py` | It defines functions to read Discord chat history and add message links to quoted replies. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `cletus_library.py` | It defines a Python library wrapper that indexes wikilink pages and opens requested ones for a chat model. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `cletus_member.py` | A Python function that answers a member message using injected dependencies, with silent failure handling and task filing. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `cletus_model.py` | The file defines a streaming gateway with sources and ID filters, price-basis rewrites, and a truncated function. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `cletus_orders.py` | The file defines Discord bot helper functions for owner identification and message processing. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `cletus_persona.py` | It defines a load function that reads a conversational profile and appends Discord-specific instructions. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `cletus_pools.py` | The file defines constants and functions to read markdown or text files from context pool folders. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `cletus_profiles.py` | The file defines profile constants, a restricted profiles dictionary, and a ProfileError class with a name-checking function. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `cletus_prompt.py` | The file defines constants, rules, and functions for building a system prompt with a data fence and hard rules. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `cletus_reply.py` | The file defines a Discord bot reply handler with leak detection, rule checking, member resolution, and a ping command. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `cletus_requests.py` | It defines functions to manage a JSONL request queue with inotify-based blocking waits. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `cletus_role_button.py` | It defines classes for an opt-in Discord role button that toggles membership and records engagement events. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `cletus_status.py` | It defines functions that query APIs and files to produce a plain text status report. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `cletus_transcripts.py` | It defines functions to append, read, and clear JSONL transcript files for conversation threads. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `cletus_voice.py` | It defines functions to load, edit, and file voice notes for a Discord bot named Cletus. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `command_allowlist.py` | It defines a Python module that loads, updates, and decides on a JSON-based command allowlist. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `command_runs.py` | It defines functions to manage command proposals, decisions, and executions on a chat transcript session dictionary. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `handoff.py` | It defines handoff helpers for swapping the model behind a live chat, including token estimation and transcript summarization. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `handoff_titles.py` | It defines a pure function that resolves slugs to titles with status labels and deduplication. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `outgoing_denylist.example.json` | It is a template JSON file with empty arrays and a comment explaining how to configure an outgoing denylist for Cletus Discord. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `outgoing_filter.py` | The file defines an outgoing text filter that blocks private codes, secrets, client data and emails before replies are sent. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `profession_context.py` | It defines a function that loads wiki pages for a chosen profession and returns context text with a note for any problems. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `profession_select.py` | The file defines functions to read profession options, list available skills, and choose a profession based on a profile. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `question_ask.py` | The file defines functions to parse questions from chat replies and send them to a dashboard API. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `question_link.py` | A Python module managing chat questions with states, file saving, and threading for delivery coordination. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `session_agent.py` | A Python module that discovers local Claude Code sessions and serves them over HTTP with Server-Sent Events. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `session_index.py` | It defines functions to manage a JSON session index, archive sessions, and list or search session rows. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_accounts.py` | Tests for accounts module functions including add, load, make_live, public_view, and live_label. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_accounts_routes.py` | A Python unittest file testing accounts API routes with mock storage and token hygiene assertions. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_adopt_fork.py` | Tests for adopt_fork.plan_fork covering valid forks, invalid inputs, and source immutability. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_agent_client.py` | Tests agent_client.py and terminal-sessions routes against a real session_agent server using synthetic fixtures. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_agent_client_events.py` | Tests per-host SSE event streams with two stub servers asserting token isolation and event filtering. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_agent_client_multihost.py` | A Python test file with multi-host stub HTTP agents and unittest cases for agent_client. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_app_glue.py` | Tests for app.py's read_env_file, read_json_safe, parse_hb_timestamp, and active project setting functions. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_app_integration.py` | Integration tests for session-agent routes using a real HTTP server and Flask test client. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_chat_claude_timeout.py` | Tests for Chat Claude timeout handling, mocking subprocess and generate to verify timeout propagation and error messages. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_chat_consult.py` | A Python unittest file testing chat_consult module's action classification and consultation routing logic. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_chat_edits_enforcement.py` | A Python test file that verifies chat edits enforcement behavior through mocked Claude and local tool interactions. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_chat_effects.py` | It defines four unittest test cases verifying static chat-effects files, CSS colour variables, documentation content, and absence of timers. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_chat_page.py` | A Python unittest file verifying the chat page HTML contains a viewport meta tag, inline favicon, and a multi-panes flag script. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_chat_paragraphs.py` | A test verifying that each streamed paragraph receives its own distinct arrival timestamp rather than a single shared stamp. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_chat_readonly.py` | A Python test file defining three unittest classes that verify read-only chat session behavior. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_chat_routes.py` | A Python test file containing three test classes for chat route endpoints with mocked session storage and streaming. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_chat_routes_preempt_stream.py` | A Python unittest file testing SSE streaming ordering and preempt behavior for a chat API endpoint. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_chat_routes_reserve_divergence.py` | Tests POST /api/chat/<id>/reserve for AC-4 divergence, happy path, and failing server call. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_chat_routes_reserve_timeout.py` | A Python unit test file verifying default and explicit timeout values for API client reserve calls and chat route message handling. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_chat_routes_swap.py` | The file contains Python unittest tests for a chat swap API endpoint with mocked dependencies. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_chat_sandbox.py` | The file contains Python unit tests for chat_sandbox policy resolution, write checks, and change checks. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_chat_sessions.py` | The file contains Python unit tests for chat_sessions footer logic and stream message cleaning. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_chat_sessions_account.py` | It is a Python unittest file testing account selection logic in chat_sessions._send_claude with mocked dependencies. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_chat_sessions_schema.py` | It contains Python unit tests for a chat sessions schema migration function and session reading behavior. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_chat_sessions_swap.py` | A Python unittest file testing the chat_sessions.swap_session function with fake data. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_chat_stop.py` | It tests POST /api/chat/<id>/stop and the stop check in the message stream using faked chat_sessions.stream_message and internal_api_client.preempt. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_chat_turn_timings.py` | It contains Python unit tests for per-turn chat timings with a scripted clock. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_chat_unfinished_turns.py` | A Python test file containing unit tests for handling unfinished chat turns in a chat sessions module. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_chat_unrequested_writes.py` | A Python test file containing unittest cases for chat audit unrequested write detection logic. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_claude_client_account.py` | Tests claude_client.generate's token_file parameter behavior using mocked subprocess calls. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_claude_client_config_import.py` | A Python unittest file testing that claude_client and config modules correctly resolve CORE_REPO_ROOT from environment variables and defaults. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_cletus_characters.py` | Python unittest file testing character book loading, page formatting, and configuration validation. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_cletus_community.py` | Tests for the Cletus community profile covering shape, place, reply routing, fake client, and draft filter queue release. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_cletus_engagement.py` | It contains Python unit tests for an engagement tracker and brain dump intake system. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_cletus_gateway.py` | A Python test file with docstring, imports, helpers, and unittest classes for signature, payload, queue, preempt, and route verification. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_cletus_greeting.py` | A Python test file containing unit tests for a Discord greeting plugin using fake channels and guilds. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_cletus_history.py` | Unit tests for the Cletus history module covering message ordering, quoting, and reply generation. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_cletus_library.py` | A Python unittest file testing a library with a fake wikilink command and various scenarios. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_cletus_member_messages.py` | Tests for cletus_member.answer_member covering happy path, privacy failures, generate errors, and task filing errors. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_cletus_orders.py` | Unit tests for order parsing, reply gating, pass rules, and pass note stripping in the cletus_orders module. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_cletus_pools.py` | A Python unittest file testing Cletus's context pools with mocked handlers and channels. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_cletus_profiles.py` | The file defines unit tests for a cletus_profiles module, covering profile loading, validation, and session offers. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_cletus_prompt.py` | A Python unittest file testing the Cletus gateway prompt and model stream with mocked Ollama calls. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_cletus_reply.py` | Unit tests for Cletus's Discord reply module covering message handling, filtering, and error scenarios. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_cletus_requests.py` | The file contains Python unit tests for the cletus_requests module, covering request handling, list management, and history reading. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_cletus_role_button.py` | The file contains Python unit tests for an opt-in role button module using a stubbed Discord client. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_cletus_status.py` | A Python unittest file testing the cletus_status module's busy lanes, lane free, waiting on owner, merged today, and report functions. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_cletus_transcripts.py` | A Python test file with unittest cases validating transcript append, read, clear, and validation functions. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_cletus_voice.py` | A Python unittest file testing the cletus_voice module's voice file handling and gap filing logic. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_command_allowlist.py` | A Python unittest file testing command allowlist registration, enabling, confirmation, and decision logic. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_command_runs.py` | The file contains Python unit tests for command proposal recording, decision handling, and execution logging. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_context_panel.py` | A Python unittest file testing context_panel functions including link extraction, row generation, message handling, and search. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_developer_ceo_profiles.py` | A Python unittest file testing developer and CEO profile loading, persona resolution, and cloud rule behavior. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_discord_gateway.py` | It contains Python unittest test cases for a Discord gateway module. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_gitattributes.py` | A Python test that builds git repos to verify VERIFY.md merge=union prevents conflicts when two branches append to the file. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_handoff.py` | It contains unittest test cases for handoff.py functions including window_tokens, estimate_tokens, transcript_tokens, needs_summary, and build_handoff. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_handoff_titles.py` | Tests for handoff_titles.resolve_handoff covering access control, invalid slugs, resolver errors, and deduplication. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_internal_api_client.py` | It contains Python unittest test cases for an internal API client module. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_limit_errors.py` | Tests classify error text as usage or rate limits and record samples as JSONL with 0600 permissions. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_mini_card.py` | A Python unittest file verifying static mini card files, their imports, palette usage, dimensions, and absence of timers. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_no_live_service.py` | A Python module that patches socket methods to raise LiveServiceReached when connecting to port 7420. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_node_client_util.py` | Unit tests for node_client_util.run_node_with_tempfile covering argument construction, JSON payload handling, timeout propagation, and temp file cleanup. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_ollama_client.py` | Tests verify ollama_client.generate uses pinned num_ctx, never-expiring keep_alive, and an X-Arbiter-Class header. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_outgoing_index.py` | A Python unittest file testing private code indexing and secret detection in outgoing filter modules. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_outreach_posting.py` | A Python unittest file testing the outreach_posting module's daily summary, project thread, quiet update, and posted route functionality. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_profession_context.py` | A Python unittest file testing profession context loading with mocked wikilink commands and temporary profiles. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_profession_select.py` | A Python unittest file testing profession selection logic with mocked storage and static profile data. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_professions.py` | It is a Python unittest file verifying profession colour distinctness and static file serving. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_question_ask.py` | Tests for parsing questions, checking applicability, and sending questions via an internal API client. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_question_link.py` | A Python test file importing modules and defining test classes with setUp methods and test methods. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_relay_service.py` | The file contains Python tests for a relay service using stub browser and model components. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_restore_plan.py` | A Python test file verifying restore_plan.build_plan behavior with mocked storage and session files. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_session_agent.py` | The file contains Python unit tests for a session_agent module, including helper tests, row tests, and session tests. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_session_index.py` | The file contains Python unit tests for session index rebuilding, listing, archiving, and unsafe ID refusal. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_session_index_routes.py` | Tests session index routes including listing, archiving, restoring, and method enforcement. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_session_storage.py` | A Python test file containing unit tests for chat session storage, legacy migration, and concurrent streaming functionality. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_set_reserved_contract.py` | A Python unittest file verifying the set_reserved function's behavior, idempotency, and atomicity. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_sidebar_state.py` | Tests for sidebar_state flags, shown list, and stop all list using temporary folders. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_sidebar_state_routes.py` | Tests the sidebar state API route with mocked storage and sessions, verifying GET, POST, validation, and stop-all behavior. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_spend_report.py` | Tests for spend_report.build_report covering accounts, lanes, warnings, professions, and data sanitization. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_spend_report_routes.py` | It contains Python unit tests for the GET /api/chat/spend-report Flask route. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_statusline_writer.py` | A Python test file defining unittest cases for a statusline writer module's snapshot, extraction, and CLI functions. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_template_store.py` | Tests for template_store extract_proposals and save_proposal functions with mocked HTTP responses. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_tool_log.py` | It contains Python unit tests for tool_log.summarize_tool_calls and chat_sessions.stream_message behavior. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_usage.py` | Tests for usage.read_usage covering percent handling, reset boundaries, stale flags, and round-trip through the real writer. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_weekly_digest.py` | It contains Python unit tests for weekly digest building, writing, and decision recording functions. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `test_write_command_design_doc.py` | A Python test file that validates a design document's content using assertions. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `.gitattributes` | The file contains a single line specifying that VERIFY.md files use union merge strategy. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `.gitignore` | Excludes Python virtual environments, cache files, compiled bytecode, databases, and log or fingerprint data files. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `README.md` | It describes a Flask chat plugin with sessions, providers, accounts, terminal sessions, Cletus, and outreach posting. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `VERIFY.md` | The file describes manual verification steps for a session agent, model swap, and multi-host terminal sessions. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `accounts.py` | A Python module providing account registry functions with JSON persistence, validation, and secure file operations. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `adopt_fork.py` | It defines a pure plan_fork function that validates inputs and returns a dictionary with command line arguments for forking a terminal session. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `app.py` | A Python module defining Flask routes, state directory setup, and helper functions for an agent-manager chat plugin. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `approval_flow.py` | A Python class that tracks brief approval counts and rates, with methods to approve briefs and check if a threshold is reached for auto-approval. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `browser_client.py` | It defines a BrowserClient interface and a StubBrowserClient subclass with type_into_chat, wait_for_reply, get_chat_content, and take_screenshot methods. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `config.py` | Defines a shared path constant CORE_REPO_ROOT resolved from an environment variable or default media path. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `context_panel.py` | It defines functions and classes for managing chat context panel rows, including link extraction, row building, and search. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `discord_gateway.py` | A Discord gateway module with a CletusGateway class, event handling, client building, and background startup. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `empty_turn_notice.py` | The function determines an empty turn reason and builds a detail message from the done reason, tool count, and token usage. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `internal_api_client.py` | It defines an HTTP client for an internal Chat API with functions for roots, commands, preemption, reservation, and streaming. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `limit_errors.py` | It defines a classify function and a record_sample function for limit errors. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `local_tool_client.py` | A Python module providing a streaming compatibility shim over an internal API client function. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `model_stats_client.py` | It defines Python functions that invoke a Node.js script to record model statistics and query a database. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `node_client_util.py` | It defines a function that writes a JSON payload to a temp file, runs a Node.js script with it, and deletes the temp file. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `ollama_client.py` | It defines a Python Ollama HTTP client with environment-based configuration and a generate function. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `outreach_posting.py` | The file defines a Discord outreach posting module with classes, error types, and async functions for managing message posting and thread creation. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `private_fingerprints.json` | The file contains an empty JSON array with no content. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `professions.py` | It defines three functions that read a JSON file and return profession colour mappings. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `project_tags.json` | It maps category tags to project labels for a chat panel selector, with unlisted projects showing as Other. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `public_fingerprints.json` | The file contains an empty JSON array with no content. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `relay_service.py` | The file defines a RelayService class that orchestrates Cletus-Araya conversations through a browser client. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `repo_visibility.json` | It records a public GitHub repository path and its API source, generated on December 6, 2026. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `requirements.txt` | Lists three Python packages with specific version numbers: flask, requests, and discord.py. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `restore_plan.py` | It defines a function that reads saved chat state and returns a plan with layout, chats, and missing session data. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `sidebar_state.py` | It defines functions to load, save, and apply chat layout flags and to list chats for stopping. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `spend_report.py` | A Python module defining a pure function that builds a spend report from accounts, usages, and lane counts. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `statusline_writer.py` | It defines functions to extract session context and rate limits from a JSON payload and write snapshots atomically. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `stop_mechanism.py` | A Python class defining a signal-based stop mechanism with attributes for stop state, reason, and listeners. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `template_store.py` | It defines a Python module that parses SAVE-TEMPLATE blocks and saves them to a remote API. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `tool_log.py` | It defines functions to summarize tool calls with scrubbed arguments and outcomes, plus a function to scrub output text. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `usage.py` | It defines a Python function that reads a JSON file containing per-account usage limits and returns a processed snapshot. | [[doc/index/agent-manager-chat-plugin-am-root]] |
| `wikilink_resolver.py` | It defines a wikilink resolver that reads a TOML config, calls a wikilink command, and returns page titles or Closed objects. | [[doc/index/agent-manager-chat-plugin-am-root]] |

## Section 2 — `Docs/`

| File | What it is for | Context |
|---|---|---|
| `Docs/AC5_20_21_VERIFICATION.md` | It verifies that AC-5, AC-20, and AC-21 propose removing live loopback-server coupling from test_agent_client.py. | [[doc/index/agent-manager-chat-plugin-am-docs]] |
| `Docs/ARCH_REVIEW_CANDIDATES.md` | The file lists three architecture review candidates with problems, solutions, and benefits. | [[doc/index/agent-manager-chat-plugin-am-docs]] |
| `Docs/FUNCTION_LENGTH_CANDIDATES.md` | It describes decomposing the api_chat_message function and includes a docstring snippet with implementation details. | [[doc/index/agent-manager-chat-plugin-am-docs]] |
| `Docs/OBSERVABILITY_FIX_CANDIDATES.md` | The file lists three observability fix candidates for silent exception handling in Python code. | [[doc/index/agent-manager-chat-plugin-am-docs]] |
| `Docs/PERFORMANCE_FIX_CANDIDATES.md` | The file lists AC-1 as a performance fix candidate for blocking I/O in a loop in agent_client.py. | [[doc/index/agent-manager-chat-plugin-am-docs]] |

## Section 3 — `cletus_adversarial/`

| File | What it is for | Context |
|---|---|---|
| `cletus_adversarial/__init__.py` | an empty file | [[doc/index/agent-manager-chat-plugin-am-cletus-adversarial]] |
| `cletus_adversarial/run.py` | The file defines a Python script that runs adversarial scenarios against a callable and writes a markdown report. | [[doc/index/agent-manager-chat-plugin-am-cletus-adversarial]] |
| `cletus_adversarial/scenarios.json` | The file defines rules and test contexts for an assistant, including adversarial injection attempts in property and lesson data. | [[doc/index/agent-manager-chat-plugin-am-cletus-adversarial]] |
| `cletus_adversarial/test_harness.py` | A Python test file with docstring, imports, helpers, and two test classes validating scenarios, checks, and gateway contracts. | [[doc/index/agent-manager-chat-plugin-am-cletus-adversarial]] |

## Section 4 — `deploy/`

| File | What it is for | Context |
|---|---|---|
| `deploy/session-agent.service` | A systemd user service template for a Claude Code session agent running a Python script on port 7450. | [[doc/index/agent-manager-chat-plugin-am-deploy]] |
| `deploy/windows.example.json` | It maps four Claude model identifiers to the numeric value one million. | [[doc/index/agent-manager-chat-plugin-am-deploy]] |

## Section 5 — `docs/`

| File | What it is for | Context |
|---|---|---|
| `docs/chat-effects.md` | The file specifies chat state visual effects, their reduced-motion alternatives, and implementation details. | [[doc/index/agent-manager-chat-plugin-am-docs-2]] |
| `docs/manual-verification-multi-chat.md` | A checklist for manually verifying multi-chat side-by-side pane layout, persistence, and behavior. | [[doc/index/agent-manager-chat-plugin-am-docs-2]] |
| `docs/mini-card.md` | The file describes a mini card component's layout, interactions, states, failure handling, and starting values. | [[doc/index/agent-manager-chat-plugin-am-docs-2]] |
| `docs/phase-4-exit-checklist.md` | A one-week owner checklist for using in-app chat without raw terminal fallback, with daily tracking tables. | [[doc/index/agent-manager-chat-plugin-am-docs-2]] |
| `docs/write-command-allowlist-design.md` | The file describes a design for an owner-approved write-command execution path in Chat, including an allowlist and confirmation gate. | [[doc/index/agent-manager-chat-plugin-am-docs-2]] |

## Section 6 — `pools/core/`

| File | What it is for | Context |
|---|---|---|
| `pools/core/roles.md` | The file lists eleven specialist roles with their responsibilities and concerns, plus explains what a concern is. | [[doc/index/agent-manager-chat-plugin-am-pools-core]] |

## Section 7 — `profiles/`

| File | What it is for | Context |
|---|---|---|
| `profiles/accountant.json` | It defines an accountant profile with closed sharing, local provider, and read-only permissions. | [[doc/index/agent-manager-chat-plugin-am-profiles]] |
| `profiles/accountant.persona.txt` | Accountant tracks usage and spending using local models, reports records, and never invents numbers or edits data. | [[doc/index/agent-manager-chat-plugin-am-profiles]] |
| `profiles/builder.json` | A JSON configuration defining a builder persona with GitHub tools, public-only sharing, and specific approval rules. | [[doc/index/agent-manager-chat-plugin-am-profiles]] |
| `profiles/builder.persona.txt` | A persona definition for Builder, an assistant that uses GitHub tools to discuss public open-source projects while protecting private data. | [[doc/index/agent-manager-chat-plugin-am-profiles]] |
| `profiles/ceo.json` | A JSON object defining a ceo profile with persona, tools, sharing, approval, skill, provider, model, cloud, edits, permissions, whitelist, and starting pages. | [[doc/index/agent-manager-chat-plugin-am-profiles]] |
| `profiles/ceo.persona.txt` | A persona defining a CEO assistant that advises on priorities while reserving final decisions and sensitive data handling for the owner. | [[doc/index/agent-manager-chat-plugin-am-profiles]] |
| `profiles/community-manager.json` | It defines a community manager profile with public sharing, read-only folder access, and draft permissions. | [[doc/index/agent-manager-chat-plugin-am-profiles]] |
| `profiles/community-manager.persona.txt` | The file defines a Community Manager persona with rules for drafting posts, managing trust levels, and protecting privacy. | [[doc/index/agent-manager-chat-plugin-am-profiles]] |
| `profiles/conversational.json` | A JSON configuration defining a conversational profile with local provider, closed sharing, and Wiki starting page. | [[doc/index/agent-manager-chat-plugin-am-profiles]] |
| `profiles/conversational.persona.txt` | The file defines a conversational persona with no tools that must not share private data or claim capabilities it lacks. | [[doc/index/agent-manager-chat-plugin-am-profiles]] |
| `profiles/creative.json` | A JSON object defining a creative profile with persona, skills, folders, and settings. | [[doc/index/agent-manager-chat-plugin-am-profiles]] |
| `profiles/creative.persona.txt` | Creative persona defines rules for character and image work, color meanings, GPU usage, and data handling. | [[doc/index/agent-manager-chat-plugin-am-profiles]] |
| `profiles/customer-service.json` | It defines a customer-service profile with closed sharing, owner-start approval, and read-only permissions. | [[doc/index/agent-manager-chat-plugin-am-profiles]] |
| `profiles/customer-service.persona.txt` | The file defines a Customer Service persona that answers facts, avoids refunds, and has no editing tools. | [[doc/index/agent-manager-chat-plugin-am-profiles]] |
| `profiles/developer.json` | A JSON object defining a developer profile with closed sharing and owner approval settings. | [[doc/index/agent-manager-chat-plugin-am-profiles]] |
| `profiles/developer.persona.txt` | A persona definition for a Developer role with rules on communication, safety, and decision-making authority. | [[doc/index/agent-manager-chat-plugin-am-profiles]] |
| `profiles/marketing.json` | It defines a marketing persona with public sharing, owner-start approval, and read-draft permissions. | [[doc/index/agent-manager-chat-plugin-am-profiles]] |
| `profiles/marketing.persona.txt` | The file defines a Marketing persona that drafts public content for owner approval while maintaining strict privacy and security boundaries. | [[doc/index/agent-manager-chat-plugin-am-profiles]] |
| `profiles/operator.json` | A JSON object defining an operator profile with tools, skills, folders, provider settings, and starting pages. | [[doc/index/agent-manager-chat-plugin-am-profiles]] |
| `profiles/operator.persona.txt` | The file defines Operator persona rules for monitoring machines, restarting allowed services, and avoiding state changes or data leaks. | [[doc/index/agent-manager-chat-plugin-am-profiles]] |
| `profiles/security.json` | A security profile with read-only folders, closed sharing, and owner-started approval. | [[doc/index/agent-manager-chat-plugin-am-profiles]] |
| `profiles/security.persona.txt` | A persona definition for a reviewer role that reads code, runs scenarios, and reports findings without editing or handling credentials. | [[doc/index/agent-manager-chat-plugin-am-profiles]] |
| `profiles/security.toml` | It defines a security-reviewer skill with read-only folders and specific allowed actions and starting pages. | [[doc/index/agent-manager-chat-plugin-am-profiles]] |
| `profiles/shopkeeper.json` | A JSON object defining a shopkeeper profile with persona, tools, sources, sharing, approval, skill, edits, and permissions. | [[doc/index/agent-manager-chat-plugin-am-profiles]] |
| `profiles/shopkeeper.persona.txt` | It defines Shopkeeper rules for inventory, allowlisted commands, sales, and data privacy. | [[doc/index/agent-manager-chat-plugin-am-profiles]] |
| `profiles/property-forager.json` | A JSON object defining a property-forager profile with a cletus_prompt persona and real-estate sources. | [[doc/index/agent-manager-chat-plugin-am-profiles]] |

## Section 8 — `routes/`

| File | What it is for | Context |
|---|---|---|
| `routes/__init__.py` | an empty file | [[doc/index/agent-manager-chat-plugin-am-routes]] |
| `routes/accounts.py` | Defines two Flask routes for listing accounts and switching the live account, returning public view data with usage snapshots. | [[doc/index/agent-manager-chat-plugin-am-routes]] |
| `routes/chat.py` | Flask blueprint defining chat API endpoints with project registry parsing and circular import handling. | [[doc/index/agent-manager-chat-plugin-am-routes]] |
| `routes/cletus.py` | The file defines a Flask route for POST /api/cletus/ask with SSE streaming, profile loading, and a folder guard. | [[doc/index/agent-manager-chat-plugin-am-routes]] |
| `routes/command_allowlist.py` | Defines Flask routes for listing, updating, and querying command allowlist decisions. | [[doc/index/agent-manager-chat-plugin-am-routes]] |
| `routes/outreach.py` | Defines a Flask blueprint with a POST route that posts released outreach items via a Discord client. | [[doc/index/agent-manager-chat-plugin-am-routes]] |
| `routes/questions.py` | Defines Flask routes for questions, answers, and server-sent events using the question_link module. | [[doc/index/agent-manager-chat-plugin-am-routes]] |
| `routes/restore_plan.py` | A Flask blueprint defining a GET route that returns a JSON restore plan from a storage directory. | [[doc/index/agent-manager-chat-plugin-am-routes]] |
| `routes/session_index.py` | Defines three Flask routes for listing, archiving, and restoring chat sessions using the session_index module. | [[doc/index/agent-manager-chat-plugin-am-routes]] |
| `routes/sidebar_state.py` | Defines Flask routes for GET and POST on /api/chat/sidebar-state to manage dashboard sidebar state flags. | [[doc/index/agent-manager-chat-plugin-am-routes]] |
| `routes/spend_report.py` | A Flask blueprint defining a GET route that builds and returns a JSON spend report from account usage data. | [[doc/index/agent-manager-chat-plugin-am-routes]] |

## Section 9 — `skills/`

| File | What it is for | Context |
|---|---|---|
| `skills/security-reviewer.md` | It defines a Security Reviewer role with scope, profile fields, mode resolution, tier, chat-start payload, and output discipline rules. | [[doc/index/agent-manager-chat-plugin-am-skills]] |

## Section 10 — `src/cletus/`

| File | What it is for | Context |
|---|---|---|
| `src/cletus/conversation.js` | It exports a conversation state machine with states, stop words, and handler functions for owner and member actions. | [[doc/index/agent-manager-chat-plugin-am-src-cletus]] |
| `src/cletus/handler.js` | It defines two async event handlers, a privacy-decision function, an opening message, and re-ask strings for a conversation system. | [[doc/index/agent-manager-chat-plugin-am-src-cletus]] |
| `src/cletus/summary.js` | It exports a function that generates a daily summary of waiting or blocked threads by joining their names, states, and times. | [[doc/index/agent-manager-chat-plugin-am-src-cletus]] |

## Section 11 — `src/digest/`

| File | What it is for | Context |
|---|---|---|
| `src/digest/__init__.py` | It defines three exported functions and provides a docstring describing a weekly community-ideas digest triggered by a daily summary count. | [[doc/index/agent-manager-chat-plugin-am-src-digest]] |
| `src/digest/keep_drop_tracker.py` | It defines a function recording keep or drop decisions with owner ID and timestamp to a JSON file. | [[doc/index/agent-manager-chat-plugin-am-src-digest]] |
| `src/digest/review_writer.py` | The file defines a Python function that writes a digest dictionary to a JSON file with metadata. | [[doc/index/agent-manager-chat-plugin-am-src-digest]] |
| `src/digest/weekly_digest.py` | A Python function that groups brain-dump entries by project and thread from daily summaries. | [[doc/index/agent-manager-chat-plugin-am-src-digest]] |

## Section 12 — `static/`

| File | What it is for | Context |
|---|---|---|
| `static/chat-effects.css` | It defines CSS variables, animations, and classes for chat pane state effects like shaking, pulsing, and disconnecting. | [[doc/index/agent-manager-chat-plugin-am-static]] |
| `static/chat-effects.js` | It exports pure functions that compute CSS effect classes and markers from a state object and reduced motion setting. | [[doc/index/agent-manager-chat-plugin-am-static]] |
| `static/chat.css` | It defines CSS variables, scrollbars, and styles for a chat panel with switcher menus and terminal rows. | [[doc/index/agent-manager-chat-plugin-am-static]] |
| `static/chat.js` | A standalone chat JavaScript file with imports, constants, and helper functions for a chat interface. | [[doc/index/agent-manager-chat-plugin-am-static]] |
| `static/mini-card-preview.html` | An HTML page titled Mini card preview that displays swipe demos and preview lists for professions and states. | [[doc/index/agent-manager-chat-plugin-am-static]] |
| `static/mini-card-preview.js` | It reads professions.json and draws example mini-cards for every profession and state. | [[doc/index/agent-manager-chat-plugin-am-static]] |
| `static/mini-card.css` | CSS defining styles for mini cards, rows, tiles, buttons, and the active chat card. | [[doc/index/agent-manager-chat-plugin-am-static]] |
| `static/mini-card.js` | A JavaScript module defining constants, pure functions for chat card models, swipe direction detection, and DOM rendering for a mini card UI. | [[doc/index/agent-manager-chat-plugin-am-static]] |
| `static/profession-palette.js` | It exports colour helpers and a DOM renderer for a profession palette preview. | [[doc/index/agent-manager-chat-plugin-am-static]] |
| `static/profession-view.js` | It defines pure functions for parsing profession API responses and rendering a profession selector band. | [[doc/index/agent-manager-chat-plugin-am-static]] |
| `static/professions-preview.html` | It displays a heading, a status paragraph, a palette root div, and loads a JavaScript module. | [[doc/index/agent-manager-chat-plugin-am-static]] |
| `static/professions-preview.js` | Fetches professions.json and renders a preview, validating the palette and displaying status messages. | [[doc/index/agent-manager-chat-plugin-am-static]] |
| `static/professions.json` | The file defines a JSON palette of profession colors with reserved color IDs and their associated labels and hex values. | [[doc/index/agent-manager-chat-plugin-am-static]] |
| `static/attention-view.js` | It exports keyOf, attentionStep, and shouldChime functions for computing attention state and chime decisions. | [[doc/index/agent-manager-chat-plugin-am-static]] |
| `static/cletus-status.js` | A JavaScript module that fetches a Discord status endpoint and displays a fixed dismissible button when the connection is not active. | [[doc/index/agent-manager-chat-plugin-am-static]] |
| `static/commands-view.js` | It exports a DOM-free renderer that converts command proposals and executions into escaped HTML cards with confirm and deny buttons. | [[doc/index/agent-manager-chat-plugin-am-static]] |
| `static/dockview-grid.js` | Defines window.DockviewGrid, a dockview-core adapter with addPane, onClose, and dispose methods. | [[doc/index/agent-manager-chat-plugin-am-static]] |
| `static/edits-view.js` | It defines functions for parsing edits API responses, building a UI band, and toggling edits state. | [[doc/index/agent-manager-chat-plugin-am-static]] |
| `static/multi-chat.js` | The file defines pure layout state helpers and a browser adapter for managing multiple chat panes. | [[doc/index/agent-manager-chat-plugin-am-static]] |
| `static/pane-state.js` | Pure functions computing a chat pane's colour, state word, classes, marker, and note from a session and list. | [[doc/index/agent-manager-chat-plugin-am-static]] |
| `static/premium-view.js` | It defines functions for premium toggle view logic, color constants, and HTTP response handling. | [[doc/index/agent-manager-chat-plugin-am-static]] |
| `static/question-view.js` | Defines holder names, question row formatting, answer row formatting, reply role labeling, and an event stream question watcher. | [[doc/index/agent-manager-chat-plugin-am-static]] |
| `static/refresh-gate.js` | A rate gate for an async refresh function with injectable timing for testability. | [[doc/index/agent-manager-chat-plugin-am-static]] |
| `static/sessions-view.js` | It exports DOM-free helpers for session switcher display logic including title truncation, status words, duration formatting, and terminal row formatting. | [[doc/index/agent-manager-chat-plugin-am-static]] |
| `static/sidebar-flags.js` | It defines constants and functions to parse chat sidebar flags from an API response and apply them to a page root element. | [[doc/index/agent-manager-chat-plugin-am-static]] |
| `static/stop-view.js` | Defines a run store with methods to track chat turns, handle stop requests, and generate view data for rendering. | [[doc/index/agent-manager-chat-plugin-am-static]] |
| `static/swap-view.js` | Four exported pure functions for provider labels, swap options, offer text, and swap request bodies. | [[doc/index/agent-manager-chat-plugin-am-static]] |
| `static/tools-view.js` | A JavaScript module exporting an esc function and a renderToolsHtml function that generates HTML for assistant tool results. | [[doc/index/agent-manager-chat-plugin-am-static]] |

## Section 13 — `static/components/`

| File | What it is for | Context |
|---|---|---|
| `static/components/usage-dial.js` | It defines a JavaScript module with pure helpers and a mount function that renders an SVG usage dial from a rate limit event payload. | [[doc/index/agent-manager-chat-plugin-am-static-components]] |

## Section 14 — `static/vendor/`

| File | What it is for | Context |
|---|---|---|
| `static/vendor/README.md` | Documents vendored streaming-markdown and dockview-core libraries with source URLs, licenses, and integration notes. | [[doc/index/agent-manager-chat-plugin-am-static-vendor]] |
| `static/vendor/dockview.js` | Vendored dockview-core 8.4.1 JavaScript with MIT license and CSS styles for drag-and-drop UI components. | [[doc/index/agent-manager-chat-plugin-am-static-vendor]] |
| `static/vendor/smd.js` | It defines token and attribute constants, helper functions, and a Parser typedef for a streaming markdown parser. | [[doc/index/agent-manager-chat-plugin-am-static-vendor]] |

## Section 15 — `templates/`

| File | What it is for | Context |
|---|---|---|
| `templates/chat.html` | The file is an HTML document titled System Chat that loads CSS and JavaScript files for a multi-pane chat interface. | [[doc/index/agent-manager-chat-plugin-am-templates]] |

## Section 16 — `test/`

| File | What it is for | Context |
|---|---|---|
| `test/chat-css.test.mjs` | A Node test file that verifies dark theme, layout, touch, and scrollbar CSS rules in chat.css. | [[doc/index/agent-manager-chat-plugin-am-test]] |
| `test/chat-effects.test.mjs` | The file contains Node.js tests for chat UI animation effects, reduced motion handling, and CSS token validation. | [[doc/index/agent-manager-chat-plugin-am-test]] |
| `test/chat-paragraphs.test.mjs` | Unit tests for chatSegmentsWithStamps that split assistant text into paragraphs with arrival-time stamps. | [[doc/index/agent-manager-chat-plugin-am-test]] |
| `test/chat-preempt-text.test.mjs` | Unit tests for buildPreemptText that verify formatted output for killed, spared, busy, mixed, and unknown action rows. | [[doc/index/agent-manager-chat-plugin-am-test]] |
| `test/chat-scrollbar.test.mjs` | It tests that chat.css styles scrollbars with 12px width, blue rounded track and thumb, fallback colors, contrast ratios, and hidden scrollbars. | [[doc/index/agent-manager-chat-plugin-am-test]] |
| `test/cletus-conversation.test.js` | It contains Node.js tests for conversation state transitions, stop word detection, privacy blocking, and history immutability. | [[doc/index/agent-manager-chat-plugin-am-test]] |
| `test/cletus-handler.test.js` | The file contains JavaScript tests for a Cletus handler module, covering conversation lifecycle, privacy checks, and reply generation. | [[doc/index/agent-manager-chat-plugin-am-test]] |
| `test/cletus-summary.test.js` | It contains six Node.js tests for a daily summary function that lists waiting and blocked threads. | [[doc/index/agent-manager-chat-plugin-am-test]] |
| `test/edits-band.test.mjs` | It contains Node.js tests checking chat.js and chat.css for the Edits band implementation. | [[doc/index/agent-manager-chat-plugin-am-test]] |
| `test/edits-view.test.mjs` | Tests for pure functions editsFromResponse, editsBand, editsPatchBody, and editsToggleOutcome in edits-view.js. | [[doc/index/agent-manager-chat-plugin-am-test]] |
| `test/mini-card.test.mjs` | It is a Node test file importing constants and functions from mini-card.js and asserting their behavior. | [[doc/index/agent-manager-chat-plugin-am-test]] |
| `test/mini-mount.test.mjs` | A Node test file verifying miniChatsFromRows and renderMiniMount helpers with a fake DOM. | [[doc/index/agent-manager-chat-plugin-am-test]] |
| `test/pane-header.test.mjs` | Tests verify chat.js and multi-chat.js contain header-related code patterns using regex assertions. | [[doc/index/agent-manager-chat-plugin-am-test]] |
| `test/pane-state.test.mjs` | The file contains Node.js tests for pane-state.js, checking paneState, needKey, criticalOf, connectedFromStatus, statusFromError, and source-text assertions on chat.js and chat.css. | [[doc/index/agent-manager-chat-plugin-am-test]] |
| `test/profession-palette.test.mjs` | Tests for profession palette validation, distance calculations, colour contrast, preview rendering and DOM output. | [[doc/index/agent-manager-chat-plugin-am-test]] |
| `test/profession-view.test.mjs` | Tests for profession-view.js helpers and source-text checks of chat.js and chat.css. | [[doc/index/agent-manager-chat-plugin-am-test]] |
| `test/archived-open.test.mjs` | Tests verify chat.js source code for archive restore button rendering, click handling, and restoreChat method behavior. | [[doc/index/agent-manager-chat-plugin-am-test]] |
| `test/attention-view.test.mjs` | It contains Node.js tests for attentionStep and shouldChime functions. | [[doc/index/agent-manager-chat-plugin-am-test]] |
| `test/commands-view.test.mjs` | Tests for the commands-view renderer, chat.js integration, and CSS styling. | [[doc/index/agent-manager-chat-plugin-am-test]] |
| `test/dockview-grid.test.mjs` | The file tests a dockview grid adapter's behavior, wiring, and integration with multi-chat.js. | [[doc/index/agent-manager-chat-plugin-am-test]] |
| `test/lost-turn-stream.test.mjs` | Tests a send method that handles chat streams ending with or without a final frame. | [[doc/index/agent-manager-chat-plugin-am-test]] |
| `test/multi-chat.test.mjs` | The file contains Node.js tests for multi-chat layout, serialization, and pane management functions. | [[doc/index/agent-manager-chat-plugin-am-test]] |
| `test/premium-view.test.mjs` | It contains Node test cases for four premium-view functions covering status parsing, band rendering, patch body generation, and toggle outcomes. | [[doc/index/agent-manager-chat-plugin-am-test]] |
| `test/question-view.test.mjs` | The file contains Node.js tests for question view functions and chat.js behavior at 375 px. | [[doc/index/agent-manager-chat-plugin-am-test]] |
| `test/refresh-gate.test.mjs` | Five tests verify createRefreshGate behavior and one test verifies chat.js wiring. | [[doc/index/agent-manager-chat-plugin-am-test]] |
| `test/sessions-view.test.mjs` | The file contains Node.js tests for a sessions-view module's formatting and ordering functions. | [[doc/index/agent-manager-chat-plugin-am-test]] |
| `test/sidebar-flags.test.mjs` | A Node test file verifying sidebar flag parsing, notice text generation, and DOM flag application behaviors. | [[doc/index/agent-manager-chat-plugin-am-test]] |
| `test/stop-view.test.mjs` | Tests for createRunStore's stop behavior, view state, and mini-card rendering using mocked fetch and DOM. | [[doc/index/agent-manager-chat-plugin-am-test]] |
| `test/swap-view.test.mjs` | Tests for providerLabel, swapOptions, offerText, and swapBody functions with various inputs and expected outputs. | [[doc/index/agent-manager-chat-plugin-am-test]] |
| `test/tools-view.test.mjs` | Tests renderToolsHtml output, chat.js integration, and chat.css styling selectors. | [[doc/index/agent-manager-chat-plugin-am-test]] |
| `test/top-bar.test.mjs` | It tests multi-chat.js and chat.js source text for top bar wiring, open-chat buttons, session switcher, and new chat behavior. | [[doc/index/agent-manager-chat-plugin-am-test]] |
| `test/usage_dial_component.test.mjs` | It contains Node.js tests for a usage dial component covering fraction conversion, color picking, formatting, state resolution, HTML rendering, change detection, and source inspection. | [[doc/index/agent-manager-chat-plugin-am-test]] |

## Section 17 — `test_fixtures/chat_sessions/`

| File | What it is for | Context |
|---|---|---|
| `test_fixtures/chat_sessions/legacy_session.json` | A JSON chat session with Claude Opus containing a user query about a nightly build and two assistant responses with timestamps. | [[doc/index/agent-manager-chat-plugin-am-test-fixtures-chat-sessions]] |

## Section 18 — `test_fixtures/session_agent/`

| File | What it is for | Context |
|---|---|---|
| `test_fixtures/session_agent/windows.json` | The file contains a JSON object mapping two model names to integer values 1000 and 2000. | [[doc/index/agent-manager-chat-plugin-am-test-fixtures-session-agent]] |

## Section 19 — `test_fixtures/session_agent/claude_home/sessions/`

| File | What it is for | Context |
|---|---|---|
| `test_fixtures/session_agent/claude_home/sessions/1001.json` | A JSON object containing session metadata including pid, sessionId, cwd, timestamps, version, kind, entrypoint, name, status, and messagingSocketPath. | [[doc/index/agent-manager-chat-plugin-am-test-fixtures-session-agent-claude-home-sessions]] |
| `test_fixtures/session_agent/claude_home/sessions/1002.json` | A JSON object containing session metadata with pid 1002, status waiting, and a permission prompt waiting reason. | [[doc/index/agent-manager-chat-plugin-am-test-fixtures-session-agent-claude-home-sessions]] |
| `test_fixtures/session_agent/claude_home/sessions/1003.json` | A JSON object containing session metadata including pid, sessionId, cwd, timestamps, version, kind, entrypoint, name, and status fields. | [[doc/index/agent-manager-chat-plugin-am-test-fixtures-session-agent-claude-home-sessions]] |
| `test_fixtures/session_agent/claude_home/sessions/1004.json` | A JSON object with pid, sessionId, cwd, startedAt, version, kind, entrypoint, name, status, and an extra_unknown_key field. | [[doc/index/agent-manager-chat-plugin-am-test-fixtures-session-agent-claude-home-sessions]] |

## Section 20 — `tests/`

| File | What it is for | Context |
|---|---|---|
| `tests/test_chat_sessions.py` | It contains Python unit tests for chat_sessions streaming with tools, covering event ordering, coalescing, tool event pairing, error handling, and text preservation. | [[doc/index/agent-manager-chat-plugin-am-tests]] |
| `tests/test_chat_sessions_footer.py` | It contains Python unittest test cases for chat_sessions footer enforcement and retry logic. | [[doc/index/agent-manager-chat-plugin-am-tests]] |
| `tests/test_chat_sessions_profession.py` | It tests that list_sessions returns a profession field set to developer for one chat and None for another. | [[doc/index/agent-manager-chat-plugin-am-tests]] |
| `tests/test_chat_sessions_recovered_reply.py` | Tests verify recovered_reply handling for chat sessions with footer-only or empty final responses. | [[doc/index/agent-manager-chat-plugin-am-tests]] |
| `tests/test_chat_stop_end.py` | A Python unittest file testing server-side chat end and stop behavior. | [[doc/index/agent-manager-chat-plugin-am-tests]] |
| `tests/test_cletus_freeze.py` | Tests for cletus_freeze covering the freeze state file, owner-only release, and freeze persistence across restarts. | [[doc/index/agent-manager-chat-plugin-am-tests]] |
| `tests/test_cletus_freeze_commands.py` | It contains Python unit tests for freeze and release commands using mocks without Discord or a model. | [[doc/index/agent-manager-chat-plugin-am-tests]] |
| `tests/test_cletus_gateway_freeze_gate.py` | A Python test file containing unit tests for the cletus_freeze_gate module using mocks and fake classes. | [[doc/index/agent-manager-chat-plugin-am-tests]] |
| `tests/test_cletus_member_branch.py` | It contains Python unittest test cases for the member branch of cletus_reply.make_handler. | [[doc/index/agent-manager-chat-plugin-am-tests]] |
| `tests/test_cletus_ping_one_member.py` | A Python unit test file with fake Discord objects testing the owner's ping command for one member. | [[doc/index/agent-manager-chat-plugin-am-tests]] |
| `tests/test_cletus_profile_resolver.py` | A Python test file containing unittest cases for profile resolution, save validation, and folder guard logic. | [[doc/index/agent-manager-chat-plugin-am-tests]] |
| `tests/test_cletus_reply_auto_freeze.py` | Tests verify that auto-freeze triggers on secrets or rule violations and skips sending. | [[doc/index/agent-manager-chat-plugin-am-tests]] |
| `tests/test_cletus_reply_ping.py` | Tests for cletus_reply.handle_ping_one_member using mocked discord and outgoing_filter modules. | [[doc/index/agent-manager-chat-plugin-am-tests]] |
| `tests/test_node_client_util.py` | Unit tests for node_client_util.run_node_with_tempfile covering argument construction, JSON payload writing, timeout propagation, and temp file cleanup. | [[doc/index/agent-manager-chat-plugin-am-tests]] |
| `tests/test_outgoing_filter.py` | Tests for blocking private code, secrets, and emails, rewriting blocked replies, and logging each block by hash. | [[doc/index/agent-manager-chat-plugin-am-tests]] |
| `tests/test_outgoing_guard_routing.py` | A Python unittest module testing routing of Discord sends through an outgoing filter guard function. | [[doc/index/agent-manager-chat-plugin-am-tests]] |
| `tests/test_outgoing_private_topics.py` | Tests for outgoing_filter guard_and_send, check, and private_topic_hit functions using unittest and mocks. | [[doc/index/agent-manager-chat-plugin-am-tests]] |
| `tests/test_security_profile.py` | It contains a Python unittest class verifying a TOML file has nine specific keys, values, no absolute paths, and no model names. | [[doc/index/agent-manager-chat-plugin-am-tests]] |
| `tests/test_wikilink_resolver.py` | The file contains Python unit tests for a wikilink resolver using a fake command and temporary files. | [[doc/index/agent-manager-chat-plugin-am-tests]] |
| `tests/chat-premium-css.test.js` | A Node test file that reads static/chat.css and asserts four premium CSS selectors exist with correct amber color and no nowrap or fixed widths. | [[doc/index/agent-manager-chat-plugin-am-tests]] |

## Section 21 — folders of binary or data files

| File | What it is for | Context |
|---|---|---|
| `test_fixtures/session_agent/claude_home/projects/-home-user-proj/` | 3 binary or data file(s) | [[doc/index/agent-manager-chat-plugin-am]] |
