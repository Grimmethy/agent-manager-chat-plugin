"""The only writer of the role activation ledger (a JSON Lines file) and its sidecar counts.

Sidecar: <stem>.counts.json next to the ledger, holding next_sweep_count and missed_count.
"""
import json
import logging
import os
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

_log = logging.getLogger(__name__)


def _sidecar(path) -> Path:
    path = Path(path)
    return path.with_name(path.stem + ".counts.json")


def _read_counts(path) -> dict:
    counts = {"next_sweep_count": 0, "missed_count": 0}
    try:
        data = json.loads(_sidecar(path).read_text(encoding="utf-8"))
        if isinstance(data, dict):
            for key in counts:
                counts[key] = int(data.get(key, 0))
    except (OSError, ValueError, TypeError):
        pass
    return counts


def _write_atomic(target, text: str) -> None:
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(target.parent), prefix=target.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, target)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _bump(path, key: str) -> None:
    counts = _read_counts(path)
    counts[key] += 1
    _write_atomic(_sidecar(path), json.dumps(counts))


def _parse(line: str):
    try:
        rec = json.loads(line)
    except ValueError:
        return None
    return rec if isinstance(rec, dict) else None


def append_activation(path, row: dict) -> str:
    """Append exactly one row. Returns the row id."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "id": row.get("id") or str(uuid.uuid4()),
        "role": row["role"],
        "task_class": row["task_class"],
        "model_id": row["model_id"],
        "pages_loaded": list(row.get("pages_loaded") or []),
        "duration": int(row["duration"]),
        "timestamp": row.get("timestamp") or datetime.now(timezone.utc).isoformat(),
        "first_try": None,
    }
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record["id"]


def mark_judged(path, id, first_try) -> bool:
    """Set first_try on an existing id in place. An unknown id adds no row and counts a next-sweep."""
    path = Path(path)
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    found = False
    out = []
    for line in lines:
        rec = _parse(line)
        if not found and rec is not None and rec.get("id") == id:
            rec["first_try"] = first_try
            line = json.dumps(rec, ensure_ascii=False)
            found = True
        out.append(line)
    if found:
        _write_atomic(path, "\n".join(out) + "\n")
    else:
        _bump(path, "next_sweep_count")
    return found


def summarize_by_role(path) -> dict:
    """{'roles': {role: {'count', 'first_activation_timestamp'}}, 'skipped': n}.
    A line is skipped when it is not a JSON object with a non-empty string role."""
    path = Path(path)
    roles = {}
    skipped = 0
    if not path.exists():
        return {"roles": roles, "skipped": 0}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = _parse(line)
        role = rec.get("role") if rec is not None else None
        if not isinstance(role, str) or not role:
            skipped += 1
            continue
        entry = roles.setdefault(role, {"count": 0, "first_activation_timestamp": None})
        entry["count"] += 1
        ts = rec.get("timestamp")
        if isinstance(ts, str) and ts and (entry["first_activation_timestamp"] is None or ts < entry["first_activation_timestamp"]):
            entry["first_activation_timestamp"] = ts
    return {"roles": roles, "skipped": skipped}


def record_activation(path, row: dict, answer):
    """Write the row; on any fault count a miss and still return the chat answer."""
    try:
        append_activation(path, row)
    except Exception as e:  # noqa: BLE001 -- the reply must never be lost to a ledger fault
        _log.warning("role activation row not written: %s: %s", type(e).__name__, e)
        try:
            _bump(path, "missed_count")
        except Exception as e2:  # noqa: BLE001 -- the sidecar must never raise out of here
            _log.warning("role activation miss not counted: %s: %s", type(e2).__name__, e2)
    return answer
