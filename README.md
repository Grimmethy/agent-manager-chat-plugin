# agent-manager-chat-plugin

The Chat plugin for agent-manager: a standalone Flask app (`app.py`) that runs as its own process, is started and stopped by the
dashboard's plugin process manager, and answers `GET /healthz` for liveness. It serves the chat sidebar and its HTTP API, a few
profile-specific routes (Cletus and Outreach) and a Discord gateway. Default port 7442 (`AGENT_MANAGER_CHAT_PLUGIN_PORT`), bound to
127.0.0.1.

## What it does

- **Chat sessions** (`chat_sessions.py`, `routes/chat.py`, `templates/chat.html`, `static/`): a persistent sidebar and a multi-pane page.
  A chat has a provider (a local model, or Claude through an account from the accounts registry), a transcript, an optional
  read-only flag and an optional reservation of the local model. Routes live under `/api/chat/` (new, sessions, message, close,
  reserve, swap, project, inject, command confirmation, templates, terminal sessions).
- **Providers.** The local provider reaches the dashboard's internal chat API over HTTP through `internal_api_client.py`
  (`local_tool_client.py` is a thin shim over it): roots, preempt, reserve, run-command and the streamed local turn. This repo holds
  no GPU lock and reads no queue state itself. The Claude provider is `claude_client.py`, which shells out to the dashboard
  repo's own Claude client (`AGENT_MANAGER_CORE_REPO_ROOT`), and `model_stats_client.py` records each call in the dashboard's
  model statistics. `ollama_client.py` holds the local model name and options.
- **Model swap** (`handoff.py`, `limit_errors.py`): change the provider or model of a live chat without losing the conversation
  (see "Model swap" below).
- **Accounts** (`accounts.py`, `routes/accounts.py`): the registry of Claude accounts a chat can use, with token files read at call time.
- **Terminal sessions** (`session_agent.py`, `statusline_writer.py`): a small stdlib-only agent that lists Claude Code terminal sessions
  on a machine and serves them read-only to the chat panel (see "Session agent" below).
- **Cletus** (`cletus_*.py`, `routes/cletus.py`, `cletus_adversarial/`, `profiles/`): a profile that answers a property-research
  client's questions from supplied data, with a signed, one-at-a-time gateway, a prompt, figure and privacy checks, a Discord community
  mode (`discord_gateway.py`, `cletus-discord.example.toml`) and an adversarial harness (`cletus_adversarial/run.py`) that plays
  scenarios against it. `src/cletus/` holds the Node side of the conversation handler and `src/digest/` the weekly digest.
- **Outreach posting** (`outreach_posting.py`, `routes/outreach.py`): publishes released posts to Discord through an injected client.

## Running

```
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
AGENT_MANAGER_CORE_REPO_ROOT=/path/to/agent-manager \
AGENT_MANAGER_INTERNAL_TOKEN=<the dashboard's internal token> \
AGENT_MANAGER_CHAT_PLUGIN_PORT=7442 \
.venv/bin/python app.py

curl localhost:7442/healthz
curl localhost:7442/api/chat/active
```

`AGENT_MANAGER_CORE_DASHBOARD_URL` (default `http://localhost:7420`) is where the dashboard's internal API listens. `app.py` currently
starts Flask's development server; a production server is a separate change.

Session storage lives at `~/.local/state/agent-manager-chat-plugin/sessions/` by default (override with
`AGENT_MANAGER_CHAT_STORAGE_DIR`), independent of the dashboard repo.

Profession colours: `static/professions.json` (preview page `static/professions-preview.html`). State effects (shake, critical pulse, disconnected, reduced motion): `docs/chat-effects.md`. Mini card and swipe at 375 px (preview page `static/mini-card-preview.html`): `docs/mini-card.md`.

## Tests

Python tests are the `test_*.py` files in the repo root and in `cletus_adversarial/` (the `tests/` folder is not collected by the command below); the browser-side modules have
`node --test` tests in `test/`. Run the Python suite from the repo root with the repo's virtualenv:

```
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest discover -p 'test*.py'
```

No test may reach a live service. `test_no_live_service.py` makes any attempt to open a socket to the dashboard's port 7420 raise
an error that fails the run, and a whole-suite run loads it; a test that needs the internal API patches `requests.request` or the
`internal_api_client` function with a fake. A test module that exercises the client imports `test_no_live_service` itself, so
it is guarded when run alone too.

No test may read or write anything under the real home folder. `test_000_sandbox_home.py` gives the test process an empty temporary
HOME. Every test module that imports Cletus code imports it before any project module, and a test in that file fails when one does not.

## Session agent (`session_agent.py`)

Standalone, stdlib-only (Python 3.12) helper that runs on the developer's machine, discovers
local Claude Code terminal sessions and serves them over HTTP for the chat panel to consume
later. It does not touch the Flask app.

```
python3 session_agent.py [--bind 127.0.0.1] [--port 7450] [--token T | AM_AGENT_TOKEN=T] \
    [--windows windows.json] [--claude-home ~/.claude] [--interval 1.0]
```

- `GET /healthz`, `GET /sessions`, `GET /sessions/<id>/transcript?since=<cursor>&limit=200`,
  `GET /events` (SSE: `session.updated`, `session.removed`, `transcript.append`).
- Sources: `claude agents --json --all` (documented), the undocumented
  `~/.claude/sessions/<pid>.json` registry (all keys optional; also the fallback if the CLI is
  unavailable) and the transcripts, tailed by byte offset.
- Context = input + cache-read + cache-creation tokens of the latest non-sidechain assistant line.
- `contextWindow` is `null` unless `--windows` maps a model-id substring to a size (the agent
  ships no numbers). `deploy/windows.example.json` lists 1,000,000 for claude-fable-5-1,
  claude-opus-5-5, claude-sonnet-5-5 and claude-haiku-5-5 per the API models page; only the
  sonnet and opus entries are confirmed inside Claude Code (contexts above 900k seen), fable and
  haiku are not. The status line's `context_window.context_window_size` is the better source
  (200000 default, 1000000 extended) is read from optional `<sessionId>.json` files
  (`{"contextWindowSize": int, "model": str, ...}`) in `--statusline-dir` (default
  `~/.local/state/agent-manager/statusline`). The file never expires (a window does not change
  within a session) but is ignored if its `model` differs from the transcript's latest model, and
  then `--windows` applies. `statusline_writer.py` is an opt-in status line command that writes them
  (fast, atomic, mode 0600, only when the window or model changed, prints e.g. `Model 14%`); it never
  touches settings. To use it, add this yourself to `~/.claude/settings.json`:
  `"statusLine": {"type": "command", "command": "python3 /path/to/statusline_writer.py"}`.
  The file's `usedPercentage`/`observedAt` are a snapshot as of the last write and are not used.
- `claude agents` is polled at most every 10 s (it costs ~0.2 s CPU per call); registry files fill
  the gaps. `GET /events?types=session` omits `transcript.append`, and the plugin's passthrough
  additionally drops everything except `session.updated`/`session.removed`, so transcript text never
  reaches the browser.
- Status mapping: `busy|idle|waiting`; CLI state `blocked` maps to `waiting`; unknown values,
  including registry status `shell` (seen once, unexplained), map to `idle`. Registry kind `bg` is reported as `background`.
  `step` is `null` while idle. Sub-agent lines live in separate `<sessionId>/subagents/` files, and
  `isSidechain` lines are excluded anyway.
- `--claude-home` redirects only the registry/transcript reads; `claude agents` still reads the
  invoking user's own config.
- Only Host/Origin names `localhost`, `127.0.0.1`, `::1` (plus the bind address and any
  `--allow-host NAME`) are served, against DNS rebinding; no CORS headers are sent. If the
  plugin reaches the agent by another hostname, pass `--allow-host` for it.
- `--token auto` generates a random token into `--token-file` (default
  `~/.local/state/agent-manager/session-agent.token`, mode 0600, a new token on every start). The
  plugin reads it per request from `AGENT_MANAGER_SESSION_AGENT_TOKEN_FILE`, so restarts need no
  reconfiguration. (Loopback with no token lets any local OS user read transcripts; prefer `auto`.)
- Rows carry `lastActivityAt` (last transcript timestamp). The switcher shows a busy session with no
  activity for an hour or more as `busy, no activity 29h` instead of a busy timer.
- Transcripts are private: loopback bind by default; a non-loopback `--bind` refuses to start
  without a token, and with a token every request needs `Authorization: Bearer <token>`.
  Message text is never logged.
- `--probe` prints a shapes-only report of the local data (no values) for format checks; see `VERIFY.md`.
- systemd template: `deploy/session-agent.service`.
- Experimental: `--allow-send` enables `POST /sessions/<id>/peer-message {"text": ...}`, which
  writes one line to the session's inbox Unix socket. The socket's wire format is
  undocumented, so the payload is an unverified placeholder (see the `TODO(peer-message)`
  block in `session_agent.py`). Peer messages are "not from the user" and cannot approve
  permission prompts.

### Showing terminal sessions in the chat panel

Set `AGENT_MANAGER_SESSION_AGENT_URL` (e.g. `http://127.0.0.1:7450`) and, if the agent uses a
token, `AGENT_MANAGER_SESSION_AGENT_TOKEN_FILE` (or `AGENT_MANAGER_SESSION_AGENT_TOKEN`) in the plugin's
environment. The session switcher then
gets a read-only "Terminal sessions" group (status, timer, current step, context size) fed by
`GET api/chat/terminal-sessions` and the SSE passthrough `GET api/chat/terminal-sessions/events`
(the token stays server-side). Unset URL = feature off; agent down = "Session agent unreachable".

### Several session agents (multi-host)

One chat panel can show terminal sessions from several machines, each running its own `session_agent.py`.

| Variable | Meaning |
|---|---|
| `AGENT_MANAGER_SESSION_AGENT_URLS` | JSON list of `{host, url, tokenFile}` objects. `host` (the name shown in the badge and used in `?host=`) and `url` are required; `tokenFile` is optional. An entry missing `host` or `url` is skipped with a log warning, a duplicate `host` keeps the first, a trailing `/` on `url` is dropped. When this variable is set and non-empty it wins over the singular variables below. If its value is not a JSON list, the feature is off (it does not fall back to the singular variables). |
| `AGENT_MANAGER_SESSION_AGENT_URL`, `AGENT_MANAGER_SESSION_AGENT_TOKEN_FILE`, `AGENT_MANAGER_SESSION_AGENT_TOKEN` | The single-host form, unchanged: when the plural variable is unset they still work and give exactly one host named `default`. A token file wins over the static token. |

- **Tokens** are read on every call (a rotated token file needs no restart), stay on the server, and each host's token is sent only to that host; a host with no token gets no `Authorization` header. No token, token path or `tokenFile` value appears in any response body or in the event stream.
- **A host that is down is skipped, not fatal.** `GET api/chat/terminal-sessions` answers `{enabled, reachable, sessions, hosts, skipped}`: `hosts` are the configured names in config order, every row in `sessions` carries a `host`, `skipped` has one `{host, reason}` per host that failed (the reason is the exception class name, or `unexpected shape`), and `reachable` is true while at least one host answered. Hosts that answered are listed as usual.
- **Events.** `GET api/chat/terminal-sessions/events?host=<name>` streams one host's events, tagged with that host. The `host` parameter is optional with a single configured host; with several it is required (400 when missing, 404 for an unknown name, 502 when that host cannot be reached).

Worked example, this machine plus one other. Token files live outside the repository, mode 0600. Use the other machine's own address.

```
AGENT_MANAGER_SESSION_AGENT_URLS='[
  {"host": "local",  "url": "http://127.0.0.1:7450", "tokenFile": "~/.local/state/agent-manager/session-agent.token"},
  {"host": "second", "url": "http://<second-machine-address>:7450", "tokenFile": "~/.config/agent-manager-chat-plugin/second-session-agent.token"}
]'
```

The first token file is the default `--token-file` of the local agent (`--token auto`). The second holds a copy of the token the second machine's agent printed or wrote; copy it by hand, keep it 0600, and never commit it. On the second machine the agent must listen beyond loopback and name the address it is reached by: `session_agent.py --bind 0.0.0.0 --token auto --allow-host <second-machine-address>` (a non-loopback bind refuses to start without a token).

**Extra chat roots.** `AGENT_MANAGER_CHAT_EXTRA_ROOTS` (colon-separated paths, for example `/path/to/repo-a:/path/to/repo-b`) adds repos that are neither plugins nor projects to the roots the chat can read. They are appended after the roots core reports, so the primary root does not change; a path that is not an existing directory, or is already listed, is skipped (deduplicated). Unset changes nothing. Roots stay read-only for the local provider.

## Model swap (multi-chat)

A live chat can change the model behind it without losing the conversation. Nothing here is checked against a real swap yet; see the `Model swap (manual)` section of `VERIFY.md`.

**Session fields and `schemaVersion` 2.** Each chat records its `provider`, `model` and `account`, plus `swaps` (one `{at, from, to}` entry per swap) and `summary`. `SCHEMA_VERSION` is 2. An older chat without those fields is upgraded automatically the next time it is written (`_migrate_session`): the four new fields get defaults and nothing else changes. The migration is lossless and the transcript is never touched.

**`POST /api/chat/<id>/swap`.** The body is `{provider: 'local' | 'claude', model?, account?}`. For `claude`, `account` must be a label from the accounts registry; leave it out to follow the live account. For `local` any `account` is ignored. An unknown or inactive chat answers 404, a bad provider or an unknown account answers 400. A swap keeps every transcript row, appends one marker row and one `swaps` entry, and always resets `claudeSessionId` to `None`: a Claude CLI session is not assumed resumable after a swap, so the new side gets its history from the transcript. If the chat holds the local reservation and the target is not local, the reservation is released first, the same way `/reserve` releases it. The response is the updated session and never a token or `tokenFile`.

**Hand-off.** On the first Claude turn after a swap, `handoff.build_handoff` prepends a hand-off: a header, the stored local summary if there is one, the last `CHAT_RECENT_TURNS_KEPT` plain rows verbatim (oldest first), and a line saying how many earlier rows are not included. The original rows are never removed or edited. When the transcript would overflow the target provider's window (`handoff.needs_summary`), the swap also asks the local model for a summary of the older rows (`summarize_older`); a summarizer error is logged and the swap carries on with the verbatim hand-off.

**New environment variables.** `AGENT_MANAGER_CHAT_CLAUDE_WINDOW_TOKENS` (default 200000) and `AGENT_MANAGER_CHAT_LOCAL_WINDOW_TOKENS` (default 49152) set the context window `handoff.window_tokens` uses per provider. A value that is not a positive integer falls back to the default. Token counts are a coarse estimate (characters / 4), only good enough to decide whether a summary is needed.

**A swap to local never takes the GPU.** Only the existing `/reserve` flow acquires the local reservation; `POST /api/chat/<id>/swap` with `provider: 'local'` never does.

**Account tokens.** The `token_file` argument of `claude_client` names a 0600 file holding an account's OAuth token. It is read at call time and passed only in the environment of the child process as `CLAUDE_CODE_OAUTH_TOKEN`; `os.environ`, the request JSON and log lines never see it. An unreadable or empty file raises `ClaudeClientError` with a fixed message that names neither the path nor any content.

**Limit-error classifier (phrases are ASSUMED).** `limit_errors.classify` recognizes a usage limit by the phrases `usage limit` or `limit reached`, and a rate limit by `429`, `rate limit` or `rate_limit`. No real limit-error text has been recorded, so these phrases are assumptions. A failed Claude turn that matches gets a `swapOffer` on its error event, and `record_sample` appends the error text to `limit-error-samples.jsonl` in the storage directory (mode 0600). **Owner step:** after the first real limit, open `limit-error-samples.jsonl` and send the shapes, so the phrases can be replaced with real ones.

## Multi-chat polish (phase 4)

Small features that make several chats easy to watch. All of them are browser-side and none changes what a chat does. The decisions live in pure modules (`static/attention-view.js`, `static/sessions-view.js`, `static/multi-chat.js` top section) with `node --test` tests; `static/chat.js` and the `multi-chat.js` browser adapter only apply them to the page. Nothing here has been checked in real use yet: see `VERIFY.md` and `docs/phase-4-exit-checklist.md`.

- **Needs-you flash and count.** A terminal session that newly becomes `waiting` flashes amber in the switcher for about 10 seconds (CSS class `waiting-flash`), then stays amber while it waits. The browser tab title gets a `(N) ` prefix with the number of waiting sessions, and every change of that number is posted to the parent page as `window.parent.postMessage({ type: 'chat-attention', count: N }, origin)`. The badge on the dashboard's own tab that would use that message is a separate change in the dashboard repo, not part of this one.
- **Optional chime.** The switcher menu ends with a "Chime when another chat needs me" checkbox, off by default and remembered in `localStorage` under `chat-chime` (`1` or `0`). When it is on and a session newly turns `waiting` and is not on screen, one short beep (880 Hz, about 0.2 s, no audio file) plays. Terminal sessions are never on screen as panes, so every newly waiting terminal session chimes while the box is ticked.
- **Phone width.** Below 760 px the multi-pane page shows one pane (the active chat, or the first open one) and hides the preset buttons. The saved layout in `chat-workspace-layout` is not touched, so widening the window restores it. Resizing is debounced by 150 ms and re-renders only when 760 px is crossed.
- **Layout templates.** The toolbar's Templates menu offers `driver + 2 workers` and `monitor grid` plus any you save with "Save current as...". A template is a preset and a pane count; choosing one keeps the chats already open, fills from the open ones, and pads with empty "New chat" slots. Your own templates live in `localStorage` under `chat-workspace-templates`, per browser.
- **Filter and jump.** The switcher menu starts with a "Filter chats" box that narrows the terminal sessions by name, folder or host as you type. With the menu open, Ctrl+1 to Ctrl+9 highlights the nth terminal session as listed; terminal sessions are read-only, so this is a highlight only. A browser may reserve Ctrl+number for its own tabs.
- **Popout panes are not available yet.** `static/vendor/dockview.js` is vendored, but nothing defines `window.DockviewGrid`, the adapter `multi-chat.js` looks for, so the plain flexbox panes are always used. Popout windows need that adapter first.

## Weekly pace of the automatic rounds

Two settings in the dashboard's `dashboard-settings.json`, read at each round (no restart). Neither has a default; one that is not set limits nothing.

- `chatRoundsAheadHours`: how far ahead of an even spread over the week the automatic rounds may run.
- `chatRoundsFreePercent`: the share of the weekly allowance the rounds leave free for urgent work.

A held round is said in the rounds status with the time it goes on. Messages of the owner and a round started with the switch are never held. Details: `weekly_pace.py`.

## Merging VERIFY.md

`VERIFY.md` is append-only: every stacked piece appends its own `## ... (piece n/m)` section to the end of the file, and the pieces are merged against each other. So two branches that each appended a section would otherwise always conflict at the end of the file even though both sides should simply be kept. To handle that, the root `.gitattributes` declares `VERIFY.md merge=union`, which uses git's built-in union merge driver: during a merge, both sides' lines are kept instead of reporting a conflict. Because each side's section is inserted at the point where that branch's file ended, the section order may interleave after a merge — check the headings after merging to make sure the logical order is what you intend. Do not use `merge=union` for source files: a union merge of code would hide real conflicts.

## License

MIT, see `LICENSE`. The files in `static/vendor/` are other projects' work and keep their own licenses.
