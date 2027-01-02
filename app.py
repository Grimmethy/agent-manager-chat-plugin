"""Standalone Chat plugin for agent-manager -- see
/home/wok/.claude/plans/immutable-noodling-axolotl.md in the agent-manager checkout that
authored this repo.

Runs as its own process, started/stopped by agent-manager's plugin_process_manager.py
(same lifecycle contract as agent-manager-hardware-plugin: GET /healthz for liveness).

Phase 3 (2026-09-15): the local-provider preempt/priority-marker/reservation logic and
roots resolution that used to be vendored here (chat_preempt.py, single_flight_lock.py --
see git history) or read agent-manager's own plugins.json/projects.json directly now go
through internal_api_client.py instead, calling the core dashboard's
/api/internal/chat/* routes over HTTP. This repo no longer reads/writes
instances//queue/ or holds any GPU lock of its own. claude_client.py and
model_stats_client.py still point directly at the core repo's own src/ files (NOT part
of the internal API -- see those modules' own headers for why).

AGENT_MANAGER_CORE_REPO_ROOT points at the core checkout (still needed by
claude_client.py/model_stats_client.py); AGENT_MANAGER_CORE_DASHBOARD_URL (default
http://localhost:7420, see internal_api_client.py) is where the internal API itself is
reached.
"""
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from flask import Flask, abort, jsonify, render_template

# --- Core-repo location + small shared utilities ----------------------------------------

from config import CORE_REPO_ROOT
ENV_FILE_PATH = CORE_REPO_ROOT / "agent-manager.env"
DASHBOARD_SETTINGS_PATH = CORE_REPO_ROOT / "dashboard-settings.json"

# This repo's own state dir (session storage) -- see chat_sessions.py's CHAT_STORAGE_DIR
# usage below. Kept separate from the core repo entirely (2026-09-15 migration, see the
# plan's "Session storage" section): a fresh ~/.local/state subtree, not the core repo's
# own root the in-tree feature used to hardcode.
STATE_DIR = Path(os.environ.get(
    "AGENT_MANAGER_CHAT_STORAGE_DIR",
    str(Path.home() / ".local/state/agent-manager-chat-plugin/sessions"),
)).resolve()
# Owner-only: this dir holds per-user session JSON (mode= is skipped when the dir
# already exists, so chmod the existing dir too -- see accounts.py's _save).
# chmod is best-effort: if the dir is owned by another user we log-and-continue
# rather than crash the plugin at import time.
STATE_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
try:
    os.chmod(STATE_DIR, 0o700)
except OSError as _chmod_err:
    # Dir pre-exists and is owned by another user (e.g. leftover from a
    # previous install or a shared home). Best-effort: we still want to use
    # the dir for session storage rather than crash at import time -- but say so,
    # because a dir that stays world-readable holds private session JSON.
    print(f"[state-dir] could not chmod {STATE_DIR} to 0700 (non-fatal): {_chmod_err}",
          file=sys.stderr, flush=True)
CHAT_STORAGE_DIR = STATE_DIR


def read_env_file(env_path: Path) -> dict:
    """Same KEY=VALUE, comment/blank-line-skipping shape agent-manager's own env parser
    reads -- kept as plain text so both stay in sync with one file format."""
    result = {}
    if not env_path.is_file():
        return result
    for line in env_path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, _, value = stripped.partition("=")
        result[key.strip()] = value.strip()
    return result


def read_json_safe(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


# Matches a `.` + at least 7 digits and captures the first 6 -- see app.py's own
# identical constant for the full PowerShell-heartbeat-timestamp rationale.
_EXCESS_FRACTIONAL_SECONDS_RE = re.compile(r"(\.\d{6})\d+")


def parse_hb_timestamp(ts: str):
    if not ts:
        return None
    normalized = _EXCESS_FRACTIONAL_SECONDS_RE.sub(r"\1", ts.replace("Z", "+00:00"))
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _active_project_setting(key: str):
    """agent-manager.env FILE wins over os.environ -- same precedence as app.py's own
    _active_project_setting, for the same reason (the core dashboard's Project tab
    switch always writes the file; os.environ can go stale across a reload there)."""
    v = read_env_file(ENV_FILE_PATH).get(key)
    if v:
        return v
    return os.environ.get(key)


def get_active_repo_root():
    return _active_project_setting("AGENT_MANAGER_REPO_ROOT")


def get_pipeline_dir():
    pipeline_dir = _active_project_setting("AGENT_MANAGER_PIPELINE_DIR")
    if pipeline_dir:
        return Path(pipeline_dir)
    repo_root = get_active_repo_root()
    return Path(repo_root) if repo_root else None


def queue_dir():
    d = get_pipeline_dir()
    return (d / "queue") if d else None


def instances_dir():
    d = get_pipeline_dir()
    return (d / "instances") if d else None


def get_second_brain_dir():
    """2026-09-15 (per-session context log, see chat_sessions.py's _build_local_messages
    and internal_chat_context_log.py): same precedence as get_active_repo_root/
    get_pipeline_dir above -- agent-manager.env FILE wins over os.environ. Returns None
    (not a raised error) when unconfigured, same fail-open contract every other optional
    setting in this module already holds itself to."""
    v = _active_project_setting("SECOND_BRAIN_DIR")
    return Path(v) if v else None


def read_dashboard_settings() -> dict:
    if not DASHBOARD_SETTINGS_PATH.is_file():
        return {}
    try:
        data = json.loads(DASHBOARD_SETTINGS_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError):
        return {}


def claude_defaults() -> dict:
    settings = read_dashboard_settings()
    return {
        "model": settings.get("claudeDefaultModel") or "sonnet",
        "effort": settings.get("claudeDefaultEffort") or "high",
    }


# --- Chat-specific glue (verbatim ports of app.py's own copies) -------------------------

def _chat_roots() -> list:
    """Ordered, deduped, existing-on-disk list of every repo Chat can touch.

    2026-09-15 (Phase 3 of the Chat-plugin extraction): now a thin wrapper around
    internal_api_client.get_roots() -- the core dashboard resolves this itself (it owns
    plugins.json/projects.json), so this repo no longer needs to read those files
    directly. Falls back to just this repo's own CORE_REPO_ROOT if the internal API call
    fails (core dashboard not running, bad token, etc.) -- same fail-open shape the
    in-tree version's own bare-PACKAGE_ROOT fallback had, so a Chat turn still has
    SOMETHING to root itself at rather than erroring outright."""
    from internal_api_client import InternalApiError, get_roots
    roots = None
    try:
        roots = get_roots() or None
    except InternalApiError:
        pass
    if roots is None:
        roots = [os.path.realpath(str(CORE_REPO_ROOT))]
    return _with_extra_roots(roots)


def _with_extra_roots(roots: list) -> list:
    """`roots` plus the repos named in AGENT_MANAGER_CHAT_EXTRA_ROOTS (paths separated by os.pathsep, e.g. the crosslister
    repo, which is neither a plugin nor a project and so is not in core's list). Appended after the core roots, so roots[0]
    stays the primary; an entry that is not an existing directory, or is already present (compared by realpath), is skipped.
    Unset or empty returns `roots` unchanged."""
    extra = [e.strip() for e in os.environ.get("AGENT_MANAGER_CHAT_EXTRA_ROOTS", "").split(os.pathsep) if e.strip()]
    if not extra:
        return roots
    out = list(roots)
    seen = {os.path.realpath(r) for r in out}
    for e in extra:
        real = os.path.realpath(e)
        if os.path.isdir(real) and real not in seen:
            out.append(real)
            seen.add(real)
    return out


def _discuss_provider_args(body: dict = None):
    """{provider, model, effort} for a chat-start call: per-call override from the
    request body, else the Models tab's saved Claude defaults (only consulted when
    provider is actually "claude")."""
    from flask import request
    if body is None:
        body = request.get_json(silent=True) or {}
    provider = (body.get("provider") or "local").strip().lower()
    if provider not in ("local", "claude"):
        provider = "local"
    model = body.get("model")
    effort = body.get("effort")
    if provider == "claude":
        defaults = claude_defaults()
        model = model or defaults["model"]
        effort = effort or defaults["effort"]
    else:
        model = None
        effort = None
    return provider, model, effort


def _call_chat(fn, *args, **kwargs):
    """Turn a known, actionable failure into a clean 4xx/5xx instead of a raw 500."""
    from claude_client import ClaudeClientError
    from internal_api_client import InternalApiError
    try:
        return fn(*args, **kwargs)
    except ClaudeClientError as e:
        abort(502, description=str(e))
    except InternalApiError as e:
        abort(502, description=str(e))
    except (TimeoutError, ConnectionError, OSError) as e:
        abort(502, description=f"local model call failed ({e}) -- it may be busy with an active worker-lane task; try again shortly.")


# --- App + routes ------------------------------------------------------------------------

app = Flask(__name__)


@app.route("/healthz")
def healthz():
    return jsonify({"ok": True})


@app.route("/chat")
def chat_page():
    """The sidebar's actual page -- served at a real, non-root, non-trailing-slash path
    on purpose: the host dashboard's generic proxy route
    (/api/plugins/<name>/proxy/<path:subpath>) requires a non-empty subpath (Werkzeug's
    `path` converter never matches an empty segment), so an iframe src of
    `/api/plugins/agent-manager-chat-plugin/proxy/` (trailing slash, empty subpath) would
    404 against it. The host's sidebar iframe points at
    `/api/plugins/agent-manager-chat-plugin/proxy/chat` instead -- every relative asset/
    API reference inside chat.html/chat.js then resolves correctly back through that same
    proxy path (see chat.html's own comment on why every href/src/fetch() there is
    relative, never absolute)."""
    return render_template("chat.html")


from routes.chat import chat_bp  # noqa: E402
from routes.accounts import accounts_bp  # noqa: E402
from routes.cletus import cletus_bp  # noqa: E402
from routes.command_allowlist import command_allowlist_bp  # noqa: E402
from routes.restore_plan import restore_plan_bp  # noqa: E402
from routes.sidebar_state import sidebar_state_bp  # noqa: E402
from routes.session_index import session_index_bp  # noqa: E402
from routes.spend_report import spend_report_bp  # noqa: E402
from routes.questions import questions_bp  # noqa: E402
from routes.manager_link import manager_link_bp  # noqa: E402

app.register_blueprint(chat_bp)
app.register_blueprint(accounts_bp)
app.register_blueprint(command_allowlist_bp)
app.register_blueprint(restore_plan_bp)
app.register_blueprint(sidebar_state_bp)
app.register_blueprint(session_index_bp)
app.register_blueprint(spend_report_bp)
app.register_blueprint(cletus_bp)
app.register_blueprint(questions_bp)
import chat_readings  # noqa: E402
app.register_blueprint(chat_readings.blueprint())
app.register_blueprint(manager_link_bp)
from routes.review_history import review_history_bp
app.register_blueprint(review_history_bp)


if __name__ == "__main__":
    import chat_sessions
    _cut_off = chat_sessions.close_unfinished_turns(CHAT_STORAGE_DIR)
    if _cut_off:
        print(f"[chat-unfinished] marked {_cut_off} turn(s) cut off by the last shutdown", file=sys.stderr, flush=True)
    import question_link
    question_link.resume(CHAT_STORAGE_DIR)
    import handoff_turns
    import cletus_handler_wake  # noqa: F401 -- it must know of a request that the restart cut off
    import chat_wake  # before resume: it must know of a wake-up that the restart cut off
    import chat_news
    import chat_rounds  # before resume, for the same reason
    import chat_waiting  # registers its turn-end listener
    import chat_quiet
    chat_sessions.turn_listeners.append(chat_quiet.check)
    handoff_turns.drained.append(chat_quiet.check)
    chat_waiting.replay_on_start(CHAT_STORAGE_DIR)  # messages kept before a restart are sent again
    handoff_turns.resume(CHAT_STORAGE_DIR)
    chat_wake.start(CHAT_STORAGE_DIR)
    if not chat_news.start(lambda: chat_rounds.check_safely(CHAT_STORAGE_DIR)):
        chat_rounds.check_safely(CHAT_STORAGE_DIR)  # a round whose last piece ended just before the shutdown
    import reviewer_feed  # a task that enters review appears as a row in the Reviewer chat
    reviewer_feed.start(CHAT_STORAGE_DIR, _chat_roots(), instances_dir())
    # After the clean-up above: the gateway can start a turn of the handler chat at once.
    try:
        import discord_gateway
        discord_gateway.start_discord_gateway()
    except RuntimeError as _gw_err:
        print(f"[discord-gateway] not started: {_gw_err}", file=sys.stderr, flush=True)
    port = int(os.environ.get("AGENT_MANAGER_CHAT_PLUGIN_PORT", "7442"))
    app.run(host="127.0.0.1", port=port)
