"""POST /api/cletus/ask: the Cletus gateway route (part 1: auth, queue, preempt). See cletus_gateway.py for the rules.

Settings from the environment: CLETUS_GATEWAY_SECRET (the shared secret; unset answers 503) and CLETUS_GATEWAY=off (the kill switch;
answers 503 {"error":"off"}). Status codes: 401 bad, missing or stale signature; 400 a body that breaks the contract; 429 busy (two
requests already waiting); 503 off, or not configured. A 200 is a text/event-stream of frames: {"type":"queued","ahead":n} while
waiting for a turn, {"type":"chunk","text":...}, {"type":"final","sources":[...]}, or {"type":"error","code":"napping"} when the wait
ran out or the model is away.

This route imports nothing from app.py (app.py imports this module to register the blueprint), and the preempt call is imported
when it is needed, so the route can be tested without the core dashboard.

Profile resolver and folder guard (load_profile, resolve_profile, validate_profile_save, check_write), for every profession id:
profiles are profiles/<id>.json, checked by cletus_profiles. A profile names its folders and never holds a path; the paths, and the
page titles a save may use, come from a JSON file outside the repo, named by CHAT_PROFILE_GUARD_CONFIG:
{"folders": {"<name>": "<absolute path>"}, "pages": ["<title>"]}. Without that file every write is refused, and so is every save
that names a folder or a page. Guard tested, not yet live: no folder-write path exists yet and no route calls these four functions.
A write route has to call check_write, check the chat's own Edits toggle too, and open the file without following symlinks
(check_write looks at the path at the time of the call and does not detect hard links).
"""
import json
import os
import sys
import time

from flask import Blueprint, Response, jsonify, request, stream_with_context

import cletus_discord_config
import cletus_gateway as gw
import cletus_profiles
import profession_select

cletus_bp = Blueprint("cletus-bp", __name__)

queue = gw.CallQueue()
limiter = gw.PreemptLimiter()
now = time.time  # tests replace this with a fixed clock
wait_timeout_s = gw.wait_timeout_s
generate_stream = gw.default_generate_stream  # the model part replaces this


def _log(line):
    print(line, file=sys.stderr, flush=True)


def _preempt():
    from internal_api_client import preempt  # imported here: it needs the core dashboard settings
    return preempt()


def _sse(frame):
    return f"data: {json.dumps(frame)}\n\n"


def _stream(ticket, data):
    try:
        if ticket.ahead > 0:
            yield _sse({"type": "queued", "ahead": ticket.ahead})
        try:
            ticket.wait(wait_timeout_s)
        except gw.Napping:
            yield _sse({"type": "error", "code": "napping"})
            return
        limiter.run(_preempt, _log)
        try:
            for frame in gw.stream_answer(data, generate_stream):
                yield _sse(frame)
        except gw.Napping:
            yield _sse({"type": "error", "code": "napping"})
        except Exception as e:  # noqa: BLE001 -- the client sees napping, the log sees the kind of failure
            _log(f"[cletus] model stream failed ({type(e).__name__})")
            yield _sse({"type": "error", "code": "napping"})
    finally:
        ticket.release()


CONVERSATIONAL = "Conversational"
GUARD_CONFIG_ENV = "CHAT_PROFILE_GUARD_CONFIG"


def load_guard_config(path=None):
    """(config, None) from the file outside the repo, or (None, why it cannot be used). See the module docstring."""
    path = path or os.environ.get(GUARD_CONFIG_ENV)
    if not path:
        return None, f"no folder config is set ({GUARD_CONFIG_ENV})"
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None, "the folder config cannot be read"
    if not isinstance(data, dict):
        return None, "the folder config is not a JSON object"
    folders, pages = data.get("folders", {}), data.get("pages", [])
    if not isinstance(folders, dict) or not all(isinstance(v, str) and os.path.isabs(os.path.expanduser(v)) for v in folders.values()):
        return None, "every folder in the folder config needs an absolute path"
    if not isinstance(pages, list) or not all(isinstance(v, str) for v in pages):
        return None, "pages in the folder config must be a list of titles"
    return {"folders": {k: os.path.expanduser(v) for k, v in folders.items()}, "pages": pages}, None


def load_profile(profession_id, profiles_dir=None):
    """(profile, None) for any profession id, or (None, why). The checks are cletus_profiles'."""
    if not isinstance(profession_id, str) or not cletus_profiles.NAME_RE.fullmatch(profession_id):
        return None, "that is not a profession id"
    path = os.path.join(profiles_dir or profession_select.PROFILES_DIR, profession_id + ".json")
    try:
        return cletus_profiles.load_profile(path)
    except TypeError:  # a list or object where a name belongs
        return None, "a value has the wrong type"


def _conversational(note):
    return {"mode": CONVERSATIONAL, "tier": "local", "note": note, "skill": None, "folders": [], "startingPages": []}


def resolve_profile(profession_id, profiles_dir=None, skills=None):
    """What a new chat of this profession gets: mode, tier ('local' or 'cloud'), note, skill, folders and startingPages. A profile
    that is unknown or refused (an unknown provider is refused), or that names an unknown skill, is Conversational on local with a
    note. Cloud needs provider 'claude' and cloud 'owner-account'; an 'owner-switch' cloud lane is not on here."""
    profile, why = load_profile(profession_id, profiles_dir)
    if why:
        return _conversational(f"The profile {profession_id!r} cannot be used ({why}), so this chat started as Conversational.")
    started = cletus_profiles.effective_profession(
        profile, profession_select.available_skills() if skills is None else skills)
    if started["note"]:
        return _conversational(started["note"])
    tier, note = "local", None
    if profile.get("provider") == "claude":
        if profile.get("cloud") == "owner-account":
            tier = "cloud"
        else:
            note = f"Cloud is not on for the {profile['name']} profile, so this chat uses the local model."
    mode = CONVERSATIONAL if profile["name"] == cletus_profiles.DEFAULT_PROFESSION else profile["name"]
    return {"mode": mode, "tier": tier, "note": note, "skill": profile.get("skill"),
            "folders": list(profile.get("folders", [])), "startingPages": list(profile.get("startingPages", []))}


def validate_profile_save(profile, profiles_dir=None, config_path=None):
    """None when this profile may be saved, else the message to show. It saves nothing."""
    name = profile.get("name") if isinstance(profile, dict) else None
    try:
        _, why = cletus_profiles.validate_profile(profile, name, str(profiles_dir or profession_select.PROFILES_DIR))
    except TypeError:
        why = "a value has the wrong type"
    if why:
        return f"Not saved: {why}."
    folders, pages = profile.get("folders", []), profile.get("startingPages", [])
    if not folders and not pages:
        return None
    config, why = load_guard_config(config_path)
    if why:
        return f"Not saved: the folders and pages cannot be checked because {why}."
    for folder in folders:
        if folder["name"] not in config["folders"]:
            return f"Not saved: unknown folder {folder['name']!r}."
    for page in pages:
        if page not in config["pages"]:
            return f"Not saved: unknown page {page!r}."
    return None


def _inside(path, root):
    return os.path.commonpath([path, root]) == root


def check_write(profession_id, folder_name, relative_path, profiles_dir=None, config_path=None):
    """(True, None) only when this profession may write relative_path inside the folder it names; else (False, why)."""
    profile, why = load_profile(profession_id, profiles_dir)
    if why:
        return False, f"the profile cannot be used: {why}"
    if profile.get("edits") != "on":
        return False, "edits are off for this profile"
    folders = profile.get("folders", [])
    granted = [f for f in folders if f["name"] == folder_name]
    if not granted:
        return False, "that folder is not in this profile"
    if any(f["access"] != "read-write" for f in granted):
        return False, "that folder is read-only"
    config, why = load_guard_config(config_path)
    if why:
        return False, why
    if folder_name not in config["folders"]:
        return False, "that folder has no configured path"
    if not isinstance(relative_path, str) or "\0" in relative_path:
        return False, "the path is not usable"
    parts = relative_path.split("/")
    if any(part in ("", ".", "..") for part in parts):  # an absolute path starts with an empty part
        return False, "the path must be a plain relative path inside the folder"
    root = os.path.realpath(config["folders"][folder_name])
    if not os.path.isdir(root):
        return False, "that folder does not exist"
    target = root
    for part in parts:
        target = os.path.join(target, part)
        if os.path.islink(target):
            return False, "the path goes through a symlink"
    for other in folders:
        if other["access"] == "read-write":
            continue
        other_path = config["folders"].get(other["name"])
        if other_path is None:
            return False, "a read-only folder of this profile has no configured path, so it cannot be ruled out"
        other_root = os.path.realpath(other_path)
        if _inside(target, other_root) or _inside(other_root, target):
            return False, "the path touches a read-only folder"
    return True, None


@cletus_bp.route("/api/cletus/discord/status", methods=["GET"])
def discord_status():
    """Whether Cletus is connected to Discord, and if not, why. Never carries the token."""
    status = cletus_discord_config.get_status()
    return jsonify({**status, "connected": status.get("state") == "connected"})


@cletus_bp.route("/api/cletus/ask", methods=["POST"])
def ask():
    if os.environ.get("CLETUS_GATEWAY", "").strip().lower() == "off":
        return jsonify({"error": "off"}), 503
    secret = os.environ.get("CLETUS_GATEWAY_SECRET", "")
    if not secret:
        return jsonify({"error": "not_configured"}), 503
    raw = request.get_data()
    if not gw.verify_signature(secret, request.headers.get("X-Cletus-Timestamp"), raw, request.headers.get("X-Cletus-Signature"), now()):
        return jsonify({"error": "unauthorized"}), 401
    try:
        body = json.loads(raw)
    except ValueError:  # includes UnicodeDecodeError
        return jsonify({"error": "bad_request"}), 400
    data, why = gw.validate_payload(body)
    if data is None:
        return jsonify({"error": "bad_request", "detail": why}), 400
    try:
        ticket = queue.enter()
    except gw.Busy:
        return jsonify({"error": "busy"}), 429
    return Response(stream_with_context(_stream(ticket, data)), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
