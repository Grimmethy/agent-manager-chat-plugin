"""Python-side wrapper for src/claude-client.js's CLI mode -- lets the dashboard's
interactive sessions (Discuss, Grill Me/Grill With Docs) use Claude Code under a
subscription as an alternative to the local Ollama model, alongside ollama_client.py.

Deliberately shells out to the Node module (`node claude-client.js <request.json>`)
rather than reimplementing the subprocess-invocation logic in Python: the auth-safety
guarantees there (refuse to run without CLAUDE_CODE_OAUTH_TOKEN, strip
ANTHROPIC_API_KEY/ANTHROPIC_AUTH_TOKEN from the child env so a stray key can never
silently switch billing to the metered API) are the entire point of that module, and a
second, separately-maintained copy of that logic in Python is exactly how the two
would drift apart over time on the one part that actually matters. One implementation
of the dangerous part, called from two languages.
"""
import json
import logging
import os
import signal
import subprocess
import tempfile
import uuid
from pathlib import Path

# 2026-09-15 (Phase 1 of the Chat-plugin extraction -- see
# /home/wok/.claude/plans/immutable-noodling-axolotl.md): claude-client.js is NOT
# vendored, despite the plan's own original assessment that it looked self-contained --
# confirmed live it actually requires src/local-client.js (10+ further pipeline-internal
# modules) AND src/sandbox.js, side-finding.js, incident-amplification.js, concepts.js --
# genuine pipeline features Chat's allow_amplification=True path really exercises (a
# Claude chat turn can raise real side-findings into the brain dump and record concept-
# build tallies), not incidental bloat safe to strip. Same "point at the core repo's real
# copy" treatment as local_tool_client.py, not vendoring.
from config import CORE_REPO_ROOT

CLAUDE_CLIENT_JS = CORE_REPO_ROOT / "src" / "claude-client.js"

# A read-only turn (chat Edits off). --allowedTools, which claude-client.js passes, only PRE-APPROVES tools: Edit, Write, Bash and the
# MCP tools stay available and a settings.json allow rule runs them under --permission-mode dontAsk. What removes them is the CLI's
# --tools and --strict-mcp-config, which claude-client.js has no request key for, so the child is pointed at a wrapper that adds both.
READ_ONLY_CLAUDE_BIN = Path(__file__).resolve().parent / "claude_read_only.sh"
# An answer that is only text: no tools, MCP servers, settings, hooks or side findings (best_model.py).
TEXT_ONLY_CLAUDE_BIN = Path(__file__).resolve().parent / "claude_text_only.sh"

# Mirrors claude-client.js's own REQUEST_TIMEOUT_MS default (300s) plus headroom for
# Node startup itself -- the JS side already enforces its own timeout on the `claude`
# subprocess; this is the outer bound on the `node` process wrapping it.
SUBPROCESS_TIMEOUT_S = 330

_log = logging.getLogger(__name__)

# Warning lines claude-client.js writes to stderr on every run. They are not the cause of a failure, so they are dropped from the error text the chat shows (the full stderr still goes to the service log).
_NOISE_PREFIXES = ("lanes: ", "dashboard-settings: ")
_TIMEOUT_MARKERS = ("ETIMEDOUT", "timed out")
_TIMEOUT_SENTENCE = 'This reply ran out of time and was stopped. Send "continue" to pick it up.'


def _client_error_text(full_text):
    """Turn claude-client.js's stripped stderr into the message the chat shows.
    Drops warning lines; if none were dropped, or nothing is left, returns full_text unchanged.
    On a timeout, puts the plain sentence first."""
    lines = full_text.splitlines()
    kept = [ln for ln in lines if not ln.strip().startswith(_NOISE_PREFIXES)]
    if len(kept) == len(lines):
        return full_text
    rest = "\n".join(kept).strip()
    if not rest:
        return full_text
    if any(m in rest for m in _TIMEOUT_MARKERS):
        return _TIMEOUT_SENTENCE + "\n" + rest
    return rest

# Node's largest timer value (2**31-1 ms). A watched Chat turn sends this as timeoutMs so the Node side's own
# timer cannot fire first: a watched turn can legitimately run longer than any fixed bound, and the Python silence
# check decides when it stops. claude-client.js uses timeoutMs as given when present (`timeout: timeoutMs || REQUEST_TIMEOUT_MS`).
WATCHED_NODE_TIMEOUT_MS = 2147483647


def claude_session_file(claude_session_id):
    """Locator for a watched Chat turn: returns the path of the Claude CLI session file for `claude_session_id`
    (under the Claude projects folder), or None when it cannot be found. Only ever stat'd, never opened for content."""
    def locate():
        if not claude_session_id:
            return None
        base = Path(os.environ.get("CLAUDE_CONFIG_DIR") or (Path.home() / ".claude")) / "projects"
        matches = sorted(base.glob(f"*/{claude_session_id}.jsonl"))
        return str(matches[0]) if matches else None
    return locate


STEP_LIMIT_MARKERS = ('Reached maximum number of turns', 'Draft turn limit exceeded')


def is_step_limit(message):
    '''True when a ClaudeClientError message is one of the step-limit strings the client already produces.'''
    text = str(message or '')
    return any(marker in text for marker in STEP_LIMIT_MARKERS)


def session_file_size(claude_session_id):
    '''Size of the Claude session file for claude_session_id right now, or None when there is none.'''
    return _session_size(claude_session_file(claude_session_id))


def assistant_text_since(claude_session_id, offset):
    '''Text the assistant wrote to the Claude session file for claude_session_id from byte offset on, in order, joined by blank
    lines. Tool calls and other rows are skipped. Returns '' when there is no session file, it cannot be read, or no text was
    written. Read only; never writes. offset None means the file did not exist before the reply, so it is read from the start.'''
    if not claude_session_id:
        return ''
    path = claude_session_file(claude_session_id)()
    if not path:
        return ''
    try:
        with open(path, 'rb') as f:
            f.seek(offset or 0)
            data = f.read()
    except OSError:
        return ''
    parts = []
    for raw in data.decode('utf-8', errors='replace').splitlines():
        try:
            row = json.loads(raw)
        except ValueError:
            continue
        message = row.get('message') if isinstance(row, dict) else None
        if not isinstance(message, dict) or row.get('type') != 'assistant':
            continue
        content = message.get('content')
        blocks = [content] if isinstance(content, str) else (content if isinstance(content, list) else [])
        for block in blocks:
            if isinstance(block, str):
                text = block
            elif isinstance(block, dict) and block.get('type') == 'text':
                text = block.get('text')
            else:
                text = None
            if text and text.strip():
                parts.append(text.strip())
    return '\n\n'.join(parts)


def _session_size(session_file):
    """Size of the watched session file right now, or None if there is none (or it cannot be stat'd)."""
    try:
        path = session_file()
        if not path:
            return None
        return os.stat(path).st_size
    except OSError:
        return None


def _stop_process_group(proc, grace_s):
    """Stop the watched claude process group only (the node process and the claude it started, which node waits for).
    SIGTERM first, SIGKILL after `grace_s`, then reap."""
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        proc.wait(timeout=grace_s)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait()


def _run_watched(argv, child_env, silence_s, session_file):
    """Run node in its own session and keep it while its Claude session file keeps growing. It is stopped only after
    `silence_s` with no growth (or straight after `silence_s` when no session file exists: the flat limit). Output goes
    to temp files so a long run cannot block on a full pipe."""
    out = tempfile.TemporaryFile("w+", encoding="utf-8")
    err = tempfile.TemporaryFile("w+", encoding="utf-8")
    try:
        popen_kwargs = {"stdout": out, "stderr": err, "text": True, "start_new_session": True}
        if child_env is not None:
            popen_kwargs["env"] = child_env
        proc = subprocess.Popen(argv, **popen_kwargs)
        last = _session_size(session_file)
        while True:
            try:
                proc.wait(timeout=silence_s)
                break
            except subprocess.TimeoutExpired:
                now = _session_size(session_file)
                if now is not None and (last is None or now > last):
                    last = now
                    continue
                _stop_process_group(proc, silence_s)
                raise ClaudeClientError(
                    f"claude -p (via claude-client.js) went silent for {silence_s:g}s and was stopped")
        out.seek(0)
        err.seek(0)
        return subprocess.CompletedProcess(argv, proc.returncode, out.read(), err.read())
    finally:
        out.close()
        err.close()


class ClaudeClientError(RuntimeError):
    """Raised when claude-client.js itself fails or refuses to run (e.g. missing
    CLAUDE_CODE_OAUTH_TOKEN) -- the message is that module's own error text, already
    written to be actionable on its own."""


def generate(prompt: str, model: str = None, effort: str = None, think: bool = False,
             temperature: float = None, num_predict: int = None,
             cwd: str = None, allowed_tools: str = None, max_turns: int = None,
             resume: str = None, add_dirs: list = None, allow_amplification: bool = False,
             token_file: str = None, timeout_s: float = None, read_only: bool = False,
             watch_session_file=None, text_only: bool = False) -> dict:
    """Same return shape as ollama_client.generate(): {"response": str, "thinking": str}.
    `think`/`temperature`/`num_predict` are accepted but ignored -- they're Ollama sampling
    knobs with no Claude Code CLI equivalent; kept in the signature only so callers built
    against ollama_client.generate()'s interface don't need a separate call shape per
    provider. `model`/`effort` map to claude-client.js's own model/effort selection
    (falling back to its CLAUDE_MODEL/CLAUDE_EFFORT env defaults when omitted).

    `cwd`/`allowed_tools`/`max_turns` are the real-file-access knobs (2026-08-17, brain-
    dump entry: "Claude in the agent-manager has no access to... the system it's housed
    inside") -- pass all three together to let this call actually Read/Grep/Glob a real
    project directory instead of claude-client.js's isolated scratch dir. Omitting them
    keeps the existing plain-text-completion behavior (no tools, no real cwd).

    `resume` (2026-08-24, Chat panel -- Brain Dump #153) is a prior call's own
    `sessionId` (returned below), threaded through to claude-client.js's `--resume` flag
    so the CLI's own session storage carries real conversation state forward -- the
    caller doesn't need to rebuild a transcript from scratch each turn the way
    Discuss/Grill already do for lack of this.

    `add_dirs` (2026-08-31, system-wide Chat panel) is a list of extra directories the
    `claude` CLI may Read/Grep/Glob/Edit/Write in on top of `cwd` -- one `--add-dir` flag
    each. The Chat panel roots `cwd` at the agent-manager repo and passes every registered
    plugin/project repo here so one conversation spans the whole system.

    `allow_amplification` (2026-09-08, Incident Amplification, see
    src/incident-amplification-marker.js's own header) opts this call into the AMPLIFY:
    marker convention -- off by default, unlike SIDE-FINDING which is always on;
    Chat panel only.

    `token_file` (HUB0008 2/11 -- pick the Claude account per call): path to a 0600
    file holding a Claude OAuth token. When given, it is read at call time (stripped)
    and handed to the `node` child as CLAUDE_CODE_OAUTH_TOKEN in the child env only --
    os.environ itself, the request JSON and any log line never see it. When None,
    nothing changes. An unreadable or empty file raises ClaudeClientError with a fixed
    message that names neither the path nor any content."""
    request = {"prompt": prompt}
    if model:
        request["model"] = model
    if effort:
        request["effort"] = effort
    if cwd:
        request["cwd"] = cwd
    if allowed_tools:
        request["allowedTools"] = allowed_tools
    if max_turns:
        request["maxTurns"] = max_turns
    if resume:
        request["resume"] = resume
    if add_dirs:
        request["addDirs"] = list(add_dirs)
    if allow_amplification:
        request["allowAmplification"] = True
    if text_only:
        request["allowSideFindings"] = False
    # timeout_s (2026-11-03): for long agentic callers such as a Chat turn. The Node side kills the
    # claude process after its own 300 s default unless the request carries timeoutMs, and this
    # wrapper bounds the node process 30 s beyond that. None keeps today's 330 s behaviour exactly.
    subprocess_timeout = SUBPROCESS_TIMEOUT_S
    if timeout_s:
        # A watched turn sends the Node timer maximum, so the Python silence check (not Node) decides when it stops.
        request["timeoutMs"] = WATCHED_NODE_TIMEOUT_MS if watch_session_file is not None else int(timeout_s * 1000)
        subprocess_timeout = timeout_s + 30

    # HUB0008 2/11: optional per-call Claude account. Read at call time and injected
    # into the CHILD env only -- never os.environ, never the request JSON (already
    # written above), never a log line or exception message. The error message is a
    # fixed string on purpose: an unreadable/empty file must reveal neither the path
    # nor any content. token_file None leaves child_env None and the call below is
    # byte-identical to today's (no env keyword at all).
    child_env = None
    if token_file is not None:
        try:
            with open(token_file, encoding="utf-8") as _tf:
                _token = _tf.read().strip()
        except OSError:
            raise ClaudeClientError("account token file is not readable")
        if not _token:
            raise ClaudeClientError("account token file is not readable")
        child_env = {**os.environ, "CLAUDE_CODE_OAUTH_TOKEN": _token}

    if max_turns:
        # claude-client.js cuts every call at DRAFT_MAX_TURNS (20 by default, sized for drafts). A caller that asks for more gets what it asked for.
        child_env = dict(child_env if child_env is not None else os.environ)
        child_env["DRAFT_MAX_TURNS"] = str(int(max_turns))

    if read_only or text_only:
        # Fail closed: a core client that no longer takes CLAUDE_CLI_BIN would run the turn with every tool, so the turn is refused.
        try:
            takes_override = "process.env.CLAUDE_CLI_BIN" in CLAUDE_CLIENT_JS.read_text(encoding="utf-8")
        except OSError:
            takes_override = False
        if not takes_override:
            raise ClaudeClientError("this turn must be read-only and claude-client.js cannot be restricted; the turn was not run")
        child_env = dict(child_env if child_env is not None else os.environ)
        child_env["CHAT_REAL_CLAUDE_BIN"] = child_env.get("CLAUDE_CLI_BIN") or "claude"
        child_env["CLAUDE_CLI_BIN"] = str(TEXT_ONLY_CLAUDE_BIN if text_only else READ_ONLY_CLAUDE_BIN)

    tmp_path = Path(tempfile.gettempdir()) / f"claude-client-req-{uuid.uuid4().hex}.json"
    try:
        tmp_path.write_text(json.dumps(request), encoding="utf-8")
        try:
            _run_kwargs = {"capture_output": True, "text": True, "timeout": subprocess_timeout}
            if child_env is not None:
                _run_kwargs["env"] = child_env
            if watch_session_file is not None and timeout_s:
                result = _run_watched(["node", str(CLAUDE_CLIENT_JS), str(tmp_path)], child_env, timeout_s, watch_session_file)
            else:
                result = subprocess.run(
                    ["node", str(CLAUDE_CLIENT_JS), str(tmp_path)], **_run_kwargs
                )
        except subprocess.TimeoutExpired as e:
            # 2026-08-24 -- caught live via the Chat panel's sibling module
            # (local_tool_client.py had the identical gap): subprocess.TimeoutExpired
            # does NOT inherit from TimeoutError, so it was never caught by any of this
            # module's own error handling OR by app.py's _call_discuss/_call_chat
            # (which only know to catch ClaudeClientError/LocalToolClientError plus the
            # builtin TimeoutError/ConnectionError/OSError trio) -- it fell all the way
            # through as a raw, unhandled 500 with no indication of what happened. Every
            # OTHER failure mode of this subprocess call already gets normalized into
            # ClaudeClientError below; a hang past SUBPROCESS_TIMEOUT_S is just as much
            # this module's own failure mode as a non-zero exit or bad JSON, and belongs
            # in the same one exception type callers already know to catch.
            raise ClaudeClientError(f"claude -p (via claude-client.js) did not respond within {subprocess_timeout:g}s") from e
    finally:
        try:
            tmp_path.unlink()
        except OSError:
            pass

    if result.returncode != 0:
        # claude-client.js's CLI mode writes its error message to stderr on failure
        # (auth guard, CLI exit failure, non-JSON output) -- already actionable text,
        # not a generic subprocess-failed message.
        full_text = (result.stderr or "claude-client.js failed with no stderr output").strip()
        _log.error("claude-client.js exited %s: %s", result.returncode, full_text)
        raise ClaudeClientError(_client_error_text(full_text))

    try:
        parsed = json.loads(result.stdout)
    except json.JSONDecodeError as e:
        raise ClaudeClientError(f"claude-client.js returned non-JSON stdout: {result.stdout[:500]}") from e

    # Prefixed to match model-provider.js's labelFor() convention on the JS pipeline
    # side -- without this, Claude-sourced stats rows are indistinguishable from a
    # hypothetical local Ollama model literally named "sonnet" in model-stats.db.
    resolved_model = model or os.environ.get("CLAUDE_MODEL", "sonnet")
    return {
        "response": parsed.get("response", ""),
        "thinking": parsed.get("thinking", ""),
        "degenerate": parsed.get("degenerate"),
        "model": f"claude:{resolved_model}",
        # 2026-08-24 (Chat panel) -- the CLI's own session id, for a caller that wants
        # real multi-turn continuity to pass back in as `resume` on its next call.
        "sessionId": parsed.get("sessionId"),
    }
