"""HTTP client for agent-manager's internal Chat API (routes/internal_chat.py in the
core repo -- see /home/wok/.claude/plans/immutable-noodling-axolotl.md, Phase 3).

Replaces this repo's own Phase 1 direct filesystem/subprocess coupling
(chat_preempt.py, single_flight_lock.py, and local_tool_client.py's own subprocess call
to the core repo's src/local-tool-client.js) for the local-provider path: preempt,
reserve, local-turn, and roots resolution now go over HTTP to the core dashboard
instead. See the plan's "Why host-side, not direct filesystem/process access" section
for why this exists at all -- the worker-kill/GPU-lock logic stays host-side, with real
authority over the core repo's own daemons/state, rather than being vendored here.

AGENT_MANAGER_CORE_DASHBOARD_URL (default http://localhost:7420) is where the core
dashboard itself listens -- distinct from AGENT_MANAGER_CORE_REPO_ROOT (a filesystem
path, still used by claude_client.py/model_stats_client.py, which were NOT part of the
internal API this phase adds -- see those modules' own headers).
"""
import json
import os

import requests

CORE_DASHBOARD_URL = os.environ.get("AGENT_MANAGER_CORE_DASHBOARD_URL", "http://localhost:7420").rstrip("/")


class InternalApiError(RuntimeError):
    """Raised when a call to the core dashboard's internal Chat API fails -- connection
    refused, a non-2xx response, or a missing/misconfigured token. Callers already know
    to catch this the same way they catch ClaudeClientError/LocalToolClientError."""


class StreamAbortedError(InternalApiError):
    """Raised when an open local-turn SSE stream is cut off after it was established
    (connection dropped, transfer error mid-stream). Subclasses InternalApiError, so existing
    `except InternalApiError` handlers still catch it."""


def _token() -> str:
    token = os.environ.get("AGENT_MANAGER_INTERNAL_TOKEN")
    if not token:
        raise InternalApiError("AGENT_MANAGER_INTERNAL_TOKEN is not set -- cannot call the core dashboard's internal Chat API")
    return token


def _headers(extra: dict = None) -> dict:
    h = {"X-Internal-Token": _token()}
    if extra:
        h.update(extra)
    return h


def _request(method: str, url: str, **kwargs) -> requests.Response:
    """Centralized HTTP helper: wraps a `requests` call in a try/except that converts
    any `requests.RequestException` (connection refused, timeout, HTTP error, etc.) into
    an `InternalApiError` with a consistent message format. Callers no longer need their
    own try/except blocks for transport failures."""
    try:
        r = requests.request(method, url, **kwargs)
        r.raise_for_status()
        return r
    except requests.RequestException as e:
        path = url[len(CORE_DASHBOARD_URL):] if url.startswith(CORE_DASHBOARD_URL) else url
        raise InternalApiError(f"{method.upper()} {path} failed: {e}") from e


def _json_body(r):
    """Parse a 2xx response's JSON body. r.json() runs outside _request's try block, so a
    non-JSON body is converted here -- otherwise it would escape as a raw decode error
    instead of InternalApiError."""
    try:
        return r.json()
    except (ValueError, requests.RequestException) as e:
        raise InternalApiError(f"non-JSON response from {r.url}: {e}") from e


def get_roots() -> list:
    r = _request("GET", f"{CORE_DASHBOARD_URL}/api/internal/chat/roots", headers=_headers(), timeout=10)
    return _json_body(r).get("roots", [])


def run_command(argv: list, repo: str, proposal_id: str, confirmed_at: str, session_id: str = None) -> dict:
    """Asks core to run ONE owner-confirmed, allowlisted command (POST /api/internal/chat/run-command; core re-validates everything itself). Returns core's reply:
    { ok, exitCode, stdout, stderr, durationMs } for a command that ran, { ok: False, refused } for one that did not. A transport failure raises InternalApiError."""
    r = _request(
        "POST", f"{CORE_DASHBOARD_URL}/api/internal/chat/run-command", headers=_headers(),
        json={"argv": argv, "repo": repo, "proposalId": proposal_id, "confirmedAt": confirmed_at, "sessionId": session_id},
        timeout=960,  # core caps a command at 900 s
    )
    return _json_body(r)


def preempt() -> list:
    r = _request("POST", f"{CORE_DASHBOARD_URL}/api/internal/chat/preempt", headers=_headers(), timeout=20)
    return _json_body(r).get("preempted", [])


RESERVE_TIMEOUT_S = 300  # the default: a CLAIM genuinely blocks on the core side behind a busy worker lane


def reserve(reservation_id: str, model: str = None, on: bool = True, timeout: float = RESERVE_TIMEOUT_S) -> dict:
    if model is None:
        model = os.environ.get("LOCAL_MODEL")
    if model is None and on:
        # The core dashboard's /api/internal/chat/reserve requires a model when CLAIMING a reservation (400 "model is required when
        # reserving"); a release does not need one. Fail fast client-side with a self-explanatory error, as InternalApiError so the
        # routes' existing handlers (502 for reserve, best-effort log for close/release) apply -- a ValueError would escape them.
        raise InternalApiError(
            "reserve(): a model is required to claim a reservation but none was provided -- "
            "pass model= explicitly or set the LOCAL_MODEL environment variable."
        )
    body = {"reservationId": reservation_id, "on": on}
    if model is not None:
        body["model"] = model
    # Genuinely blocking on the server side (single_flight_lock.acquire() can wait
    # for a worker lane's current call) -- so the DEFAULT stays long: the user's reserve toggle
    # must not give up and return 502 while the core request keeps waiting and then records a
    # reservation the UI says does not exist. Only a best-effort caller (the per-message refresh
    # of an already-reserved session) passes a short `timeout`.
    r = _request("POST", f"{CORE_DASHBOARD_URL}/api/internal/chat/reserve", headers=_headers(),
                   json=body, timeout=timeout)
    return _json_body(r)


def stream_local_turn(*, messages: list = None, prompt: str = None, max_turns: int = 5,
                       source: str = None, allow_write: bool = False, primary_root: str = None,
                       extra_roots: list = None, force_summary_on_cap: bool = False,
                       allow_amplification: bool = False, context_log_session_id: str = None):
    """Generator sibling of local_tool_client.py's own stream_plan_with_tools -- yields
    {"type": "chunk"|"final", ...} items from the core dashboard's SSE stream instead of
    a local Node subprocess. On transport failures (connection refused, non-2xx, missing
    token), raises InternalApiError -- consistent with the non-streaming helpers
    (get_roots, preempt, reserve, run_command). Read timeout matches local_tool_client.py's
    own SUBPROCESS_TIMEOUT_S ceiling (6000s) -- a real multi-turn call can legitimately
    run that long."""
    body = {"maxTurns": max_turns}
    if messages is not None:
        body["messages"] = messages
    else:
        body["prompt"] = prompt
    if source:
        body["source"] = source
    if allow_write:
        body["allowWrite"] = True
    if primary_root:
        body["primaryRoot"] = primary_root
    if extra_roots:
        body["extraRoots"] = list(extra_roots)
    if force_summary_on_cap:
        body["forceSummaryOnCap"] = True
    if allow_amplification:
        body["allowAmplification"] = True
    if context_log_session_id:
        body["contextLogSessionId"] = context_log_session_id

    try:
        with _request("POST", f"{CORE_DASHBOARD_URL}/api/internal/chat/local-turn",
                      headers=_headers({"Accept": "text/event-stream"}),
                      json=body, stream=True, timeout=(10, 6000)) as r:
            for line in r.iter_lines(decode_unicode=True):
                if not line or not line.startswith("data: "):
                    continue
                try:
                    yield json.loads(line[len("data: "):])
                except json.JSONDecodeError:
                    continue
    except InternalApiError:
        raise
    except Exception as e:
        # Raised while iterating an already-open stream (e.g. iter_lines after a dropped
        # connection). Only the exception type is reported -- never the URL or token.
        raise StreamAbortedError(f"local-turn stream aborted mid-stream ({type(e).__name__})") from e
