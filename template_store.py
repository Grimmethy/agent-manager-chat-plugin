"""Saving reusable templates authored in Chat into the forge apps that consume them.

The local model's shell is read-only, so it cannot write a template file itself, and it
should not save on its own either. Instead it ends a reply with a SAVE-TEMPLATE block;
THIS module turns that into a PROPOSAL shown in the chat as an editable card with a Save
button. Only when the user clicks Save does the plugin validate it and save it through the
target app's own entry API (comment-preserving, the same route the app's own "add entry"
boxes use):

    SAVE-TEMPLATE: scene | high school classroom
    empty high school classroom, wide establishing view, rows of desks, ...
    END-TEMPLATE

Kinds are a closed registry (KINDS) mapping to an app + target; adding a kind is one
entry. Saving never overwrites: an existing key is reported back, not replaced. Every
outcome (saved / refused / failed) is returned as a result dict so the caller can put it in
the transcript -- nothing here is allowed to fail silently.

Parsing and validation of the block text live in template_parser (no I/O); this module
owns the registry, the locks and the HTTP save route.
"""
import os
import threading

import requests

from template_parser import _clean_text, _validate, parse_blocks

PROMPTFORGE_URL = os.environ.get("PROMPTFORGE_URL", "http://localhost:7430").rstrip("/")

# kind -> where it is saved and how it shows up for the user.
KINDS = {
    "scene": {
        "app": "PromptForge",
        "base_url": lambda: PROMPTFORGE_URL,
        "target": "backgrounds",   # data/backgrounds.yaml == the Setting dropdown
        "where": "the Setting dropdown",
    },
}

MAX_BLOCKS_PER_TURN = 3


# --- Per-(target, key) locks that serialise the get-then-add window -----------------------
_save_locks: dict = {}
_locks_guard = threading.Lock()


def _key_lock(target: str, key: str) -> threading.Lock:
    """Return (creating if needed) the per-(target,key) lock that serialises the
    get-then-add sequence so two threads in this process cannot interleave their writes."""
    pair = (target, key)
    with _locks_guard:
        if pair not in _save_locks:
            _save_locks[pair] = threading.Lock()
        return _save_locks[pair]


def save_template(block: dict) -> dict:
    """Saves one parsed block. Returns {ok, kind, key, message}.

    Concurrency: the get+add pair is serialised per (target, key) via an in-process
    threading.Lock, and a post-add verification read detects any cross-process overwrite.
    The "never overwrite" guarantee holds for same-process callers; cross-process races
    are detected and reported rather than silently applied."""
    out = {"ok": False, "status": "failed", "kind": block["kind"], "key": block["key"], "message": ""}
    problem = _validate(block, KINDS)
    if problem:
        out["message"] = problem
        return out
    kind = KINDS[block["kind"]]
    base = kind["base_url"]()
    with _key_lock(kind["target"], block["key"]):
        try:
            r = requests.post(f"{base}/api/entry", json={"action": "get", "target": kind["target"], "key": block["key"]}, timeout=10)
            r.raise_for_status()
            if (r.json().get("value") or "").strip():
                out["message"] = f"'{block['key']}' already exists in {kind['app']} -- not overwritten (pick another name or edit it there)"
                return out
            r = requests.post(
                f"{base}/api/entry",
                json={"action": "add", "target": kind["target"], "path": [], "key": block["key"], "value": block["text"]},
                timeout=15,
            )
            if r.status_code >= 400:
                try:
                    body = r.json()
                except ValueError:
                    body = None
                err = body.get("error", r.status_code) if isinstance(body, dict) else f"HTTP {r.status_code}: {r.text[:200]}"
                out["status"] = "refused"
                out["message"] = f"{kind['app']} refused it: {err}"
                return out
            # Post-add verification: detect a cross-process writer that slipped past the
            # in-process lock and overwrote our value between our add and now.
        except (requests.RequestException, ValueError) as e:
            out["status"] = "unreachable"
            out["message"] = f"could not reach {kind['app']} at {base} ({e})"
            return out
        # The add has succeeded: a failure from here on must not be reported as unreachable.
        try:
            verify = requests.post(
                f"{base}/api/entry",
                json={"action": "get", "target": kind["target"], "key": block["key"]},
                timeout=10,
            )
            verify.raise_for_status()
            stored = (verify.json().get("value") or "").strip()
        except (requests.RequestException, ValueError) as e:
            out["status"] = "added_unverified"
            out["message"] = (
                f"'{block['key']}' was added to {kind['app']} but could not be re-read to confirm it ({e}) -- check it there"
            )
            return out
        if stored != block["text"].strip():
            out["message"] = (
                f"'{block['key']}' was saved but then overwritten by a concurrent writer "
                f"before we could confirm it -- your text was replaced (re-save or edit it in {kind['app']})"
            )
            return out
    out["ok"] = True
    out["status"] = "saved"
    out["message"] = f"Saved {block['kind']} template '{block['key']}' to {kind['app']} -- it now appears in {kind['where']}."
    return out


def extract_proposals(response: str):
    """Strips SAVE-TEMPLATE blocks out of the reply and returns (text, proposals).
    Nothing is saved here -- each proposal is {kind,key,text,status:'proposed',message:''}
    for the UI to render with a Save button. Extra blocks past MAX_BLOCKS_PER_TURN are
    dropped with a visible note rather than silently."""
    cleaned, blocks = parse_blocks(response)
    if not blocks:
        return response, []
    proposals = [{"kind": b["kind"], "key": b["key"], "text": b["text"], "status": "proposed", "message": ""}
                 for b in blocks[:MAX_BLOCKS_PER_TURN]]
    text = cleaned.rstrip() + "\n"
    if len(blocks) > MAX_BLOCKS_PER_TURN:
        text += f"\n*(Only the first {MAX_BLOCKS_PER_TURN} template proposals are shown; {len(blocks) - MAX_BLOCKS_PER_TURN} more were dropped.)*\n"
    return text, proposals


_TRANSCRIPT_KEY = "transcript"
_TEMPLATES_KEY = "templates"
MISSING_SOURCE_MESSAGE = "proposal source missing from session"


def _proposal_source(session, entry_index, tpl_index):
    """Returns the proposal dict stored at the transcript sub-path of `session`, or None
    when the session, entry, templates list or index is missing or not the expected type.
    Never raises."""
    if not isinstance(session, dict):
        return None
    try:
        entry = session[_TRANSCRIPT_KEY][entry_index]
        prop = entry[_TEMPLATES_KEY][tpl_index]
    except (IndexError, KeyError, TypeError):
        return None
    return prop if isinstance(prop, dict) else None


def save_proposal(session: dict, entry_index: int, tpl_index: int, key=None, text=None) -> dict:
    """Saves proposal `tpl_index` on transcript entry `entry_index` (optionally with the
    user's edited name/text), records the outcome on the proposal, and returns it. The
    caller persists the session. A saved proposal is never saved twice."""
    prop = _proposal_source(session, entry_index, tpl_index)
    if prop is None:
        return {"kind": None, "key": None, "text": "", "status": "failed",
                "message": MISSING_SOURCE_MESSAGE}
    if prop["status"] in ("saved", "added_unverified"):
        return prop
    if key is not None:
        prop["key"] = str(key).strip()
    if text is not None:
        prop["text"] = _clean_text(str(text))
    result = save_template(prop)
    prop["status"] = "saved" if result["ok"] else ("added_unverified" if result["status"] == "added_unverified" else "failed")
    prop["message"] = result["message"]
    return prop
