"""Owner-approved write commands on the chat transcript (owner decisions 2026-10-25; contract: docs/write-command-allowlist-design.md section 6).

The chat can only PROPOSE a command (core's propose_command tool); the proposal rides on the turn's final event and is stored on the assistant transcript
entry as `commandProposals`. Nothing runs until the owner presses Confirm in the pane: that persists the decision FIRST (status 'confirmed', `decidedAt`), then
core's restricted runner is called with that timestamp, and the scrubbed, clipped result is stored as `commandExecutions`. Everything lives on the transcript entry
itself, so the audit trail is exactly what the owner sees and survives a reload.

Pure functions over the session dict; the route in routes/chat.py does the storage writes and the call to core.
"""
import hashlib
import json
from datetime import datetime, timezone

import tool_log

STATUSES = ("pending", "confirmed", "denied", "ran", "ended")
PROPOSAL_KINDS = ("money", "public", "delete", "permission", "switch-on")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def compute_digest(kind: str, repo: str, argv, why: str) -> str:
    """SHA-256 hex digest of the canonical JSON of [kind, repo, argv, why]: the value a press must echo back for owner_decide to accept it."""
    canonical = json.dumps([kind, repo, list(argv), why], sort_keys=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def current_digest(proposal: dict) -> str:
    """The digest of the command as it is stored NOW. A stored digest is not proof: it says what the command was when it was proposed."""
    return compute_digest(proposal.get("kind"), proposal["repo"], proposal["argv"], proposal["why"])


def record_proposals(entry: dict, proposals) -> None:
    """Stores core's accepted proposals ([{proposalId, repo, argv, why}]) on the assistant entry as pending; junk entries are skipped."""
    stored = []
    for p in proposals or []:
        if not isinstance(p, dict) or not isinstance(p.get("proposalId"), str) or not p["proposalId"]:
            continue
        if not isinstance(p.get("argv"), list) or not isinstance(p.get("repo"), str):
            continue
        kind = p.get("kind") if p.get("kind") in PROPOSAL_KINDS else "money"
        argv = [str(a) for a in p["argv"]]
        why = str(p.get("why") or "")
        stored.append({
            "proposalId": p["proposalId"], "repo": p["repo"], "argv": argv,
            "why": why, "status": "pending", "decidedAt": None,
            "kind": kind, "digest": compute_digest(kind, p["repo"], argv, why),
        })
    if stored:
        entry["commandProposals"] = stored


def find_proposal(session: dict, proposal_id: str):
    """(entry, proposal) for a proposalId anywhere in the transcript, else (None, None)."""
    for entry in session.get("transcript", []):
        for proposal in entry.get("commandProposals") or []:
            if proposal.get("proposalId") == proposal_id:
                return entry, proposal
    return None, None


def decide(session: dict, proposal_id: str, action: str, now: str = None) -> dict:
    """Persisted owner decision: a pending proposal becomes 'confirmed' or 'denied' with decidedAt. LookupError when there is no such proposal, ValueError for an
    unknown action or one that is already decided (a second click can never run it twice).

    This serves the dashboard Confirm button, which has no account to name. A press that comes from Discord must use owner_decide, never decide."""
    if action not in ("confirm", "deny"):
        raise ValueError("action must be confirm or deny")
    _, proposal = find_proposal(session, proposal_id)
    if proposal is None:
        raise LookupError(proposal_id)
    if proposal.get("status") != "pending":
        raise ValueError(f"this proposal is already {proposal.get('status')}")
    proposal["status"] = "confirmed" if action == "confirm" else "denied"
    proposal["decidedAt"] = now or _now_iso()
    return proposal


def owner_decide(session: dict, proposal_id: str, action: str, account_id, owner_user_id, digest: str, now: str = None) -> dict:
    """Owner-gated decision for a press that comes from Discord. The press is accepted only when owner_user_id is set, account_id equals it and digest is
    the proposal's current digest. Otherwise the status does not change, the press is appended to the entry's commandAttempts and PermissionError is raised.
    An accepted press does what decide does, once (a second press raises ValueError). The dashboard Confirm button has no account and uses decide, not this."""
    if action not in ("confirm", "deny"):
        raise ValueError("action must be confirm or deny")
    entry, proposal = find_proposal(session, proposal_id)
    if proposal is None:
        raise LookupError(proposal_id)
    if not owner_user_id:
        reason = "no owner is configured"
    elif account_id != owner_user_id:
        reason = "this account is not the owner"
    elif not isinstance(digest, str) or digest != compute_digest(
            proposal.get("kind"), proposal["repo"], proposal["argv"], proposal["why"]):
        reason = "the proposal changed since it was shown"
    else:
        return decide(session, proposal_id, action, now)
    entry.setdefault("commandAttempts", []).append(
        {"time": now or _now_iso(), "proposalId": proposal_id, "accountId": account_id, "action": action, "reason": reason})
    raise PermissionError(reason)


def reconcile_on_load(session: dict, session_ended: bool = False) -> None:
    """When the session has ended, every pending proposal becomes 'ended' (it ended without a decision). Otherwise nothing changes."""
    if not session_ended:
        return
    for entry in session.get("transcript", []):
        for proposal in entry.get("commandProposals") or []:
            if proposal.get("status") == "pending":
                proposal["status"] = "ended"


def replace_proposal(session: dict, old_id: str, new_id: str, argv, why: str) -> dict:
    """The old proposal becomes 'ended' and a new pending proposal with its own digest is added to the same entry, keeping the old repo and kind."""
    entry, old = find_proposal(session, old_id)
    if old is None:
        raise LookupError(old_id)
    if old.get("status") != "pending":
        raise ValueError(f"this proposal is already {old.get('status')}")
    if find_proposal(session, new_id)[1] is not None:
        raise ValueError(f"a proposal with id {new_id} already exists")
    kind = old.get("kind") if old.get("kind") in PROPOSAL_KINDS else "money"
    argv = [str(a) for a in argv]
    why = str(why or "")
    old["status"] = "ended"
    new = {"proposalId": new_id, "repo": old["repo"], "argv": argv, "why": why, "status": "pending",
           "decidedAt": None, "kind": kind, "digest": compute_digest(kind, old["repo"], argv, why)}
    entry["commandProposals"].append(new)
    return new


def record_execution(session: dict, proposal_id: str, reply) -> dict:
    """Stores core's reply for a confirmed proposal as a scrubbed, clipped `commandExecutions` row on the same entry and marks the proposal 'ran' when the
    command really started (the reply has an exitCode key). A refusal or a transport failure is stored too (ok False, the reason in stderr)."""
    entry, proposal = find_proposal(session, proposal_id)
    if proposal is None:
        raise LookupError(proposal_id)
    if proposal.get("status") != "confirmed":
        raise ValueError(f"only a confirmed proposal can run, this one is {proposal.get('status')}")
    reply = reply if isinstance(reply, dict) else {"ok": False, "refused": "core returned no usable reply"}
    ran = "exitCode" in reply
    row = {
        "proposalId": proposal_id, "argv": proposal["argv"], "repo": proposal["repo"], "confirmedAt": proposal.get("decidedAt"),
        "exitCode": reply.get("exitCode") if ran else None, "ok": bool(reply.get("ok")) and ran,
        "stdout": tool_log.scrub_output(reply.get("stdout")),
        "stderr": tool_log.scrub_output(reply.get("stderr") if ran else (reply.get("refused") or "not run")),
        "durationMs": reply.get("durationMs") if isinstance(reply.get("durationMs"), int) else None,
    }
    entry.setdefault("commandExecutions", []).append(row)
    if ran:
        proposal["status"] = "ran"
    return row


def context_note(entry: dict) -> str:
    """One short block for the model's context on later turns: each proposal's state and, for a run, its exit code and the start of its output. '' when the
    entry has no proposals."""
    lines = []
    runs = {r.get("proposalId"): r for r in entry.get("commandExecutions") or []}
    for p in entry.get("commandProposals") or []:
        cmd = " ".join(p.get("argv") or [])
        status = p.get("status")
        if status == "pending":
            lines.append(f"[Proposed command awaiting the owner's confirmation (not run): {cmd}]")
        elif status == "denied":
            lines.append(f"[The owner denied the proposed command (not run): {cmd}]")
        elif status == "ended":
            lines.append(f"[The proposed command ended without a decision and was not run: {cmd}]")
        else:
            run = runs.get(p.get("proposalId"))
            if run is None:
                lines.append(f"[The owner confirmed the proposed command; it has not reported back yet: {cmd}]")
            elif run.get("exitCode") is None:
                lines.append(f"[The owner confirmed the command but it did not run: {cmd} -- {run.get('stderr')}]")
            else:
                out = (run.get("stdout") or "").strip()[:600]
                err = (run.get("stderr") or "").strip()[:300]
                lines.append(
                    f"[Command run with the owner's approval: {cmd} -> exit {run['exitCode']}"
                    + (f"; output: {out}" if out else "") + (f"; errors: {err}" if err else "") + "]"
                )
    return ("\n" + "\n".join(lines)) if lines else ""
