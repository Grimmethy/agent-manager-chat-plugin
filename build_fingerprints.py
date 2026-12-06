#!/usr/bin/env python3
"""Build private_fingerprints.json and public_fingerprints.json from repo_visibility.json.

One-shot: runs once when invoked and exits. Writes only SHA-256 hex digests of
normalised windows of WINDOW_LINES lines. No source text is stored or printed.

Usage
    python3 -I build_fingerprints.py <repo_visibility.json> [--out-dir DIR]

Fail closed: only an explicit "public" visibility is treated as public. Any other
value ("private", "unknown", "error", ...) is hashed into the private output.

repo_visibility.json has no licence or commit field. The commit is read from the
local checkout with read-only git; licence is written as null.
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile

WINDOW_LINES = 6
assert WINDOW_LINES >= 6, "windows must be at least 6 normalised lines"
MAX_FILE_BYTES = 1024 * 1024
SKIP_DIRS = {".git", ".venv", "node_modules", "__pycache__"}
PRIVATE_OUT = "private_fingerprints.json"
PUBLIC_OUT = "public_fingerprints.json"
REQUIRED_FIELDS = ("path", "visibility")


class InputError(Exception):
    pass


def load_repos(input_path):
    try:
        with open(input_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        raise InputError(f"cannot read {input_path}: {exc}")
    if not isinstance(data, dict) or not isinstance(data.get("repos"), dict):
        raise InputError("missing field: repos (must be an object)")
    repos = data["repos"]
    for key in sorted(repos):
        entry = repos[key]
        if not isinstance(entry, dict):
            raise InputError(f"repo {key!r}: entry is not an object")
        for field in REQUIRED_FIELDS:
            if field not in entry:
                raise InputError(f"repo {key!r}: missing field: {field}")
    return repos


def normalised_lines(text):
    out = []
    for line in text.splitlines():
        line = line.rstrip()
        if line:
            out.append(line)
    return out


def window_hashes(lines):
    hashes = []
    for i in range(len(lines) - WINDOW_LINES + 1):
        block = "\n".join(lines[i:i + WINDOW_LINES]).encode("utf-8")
        hashes.append(hashlib.sha256(block).hexdigest())
    return hashes


def read_text(abs_path):
    """Return (text, None) or (None, skip_reason). Never returns content in reasons."""
    try:
        if os.path.islink(abs_path):
            return None, "symlink"
        if os.path.getsize(abs_path) > MAX_FILE_BYTES:
            return None, "too large"
        with open(abs_path, "rb") as fh:
            raw = fh.read()
    except OSError as exc:
        return None, f"unreadable ({exc.strerror})"
    if b"\x00" in raw:
        return None, "binary"
    try:
        return raw.decode("utf-8"), None
    except UnicodeDecodeError:
        return None, "not utf-8"


def scan_repo(repo_path, key):
    """Return sorted list of (relative_path, hashes) for files with at least one window."""
    results = []
    for dirpath, dirnames, filenames in os.walk(repo_path):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            abs_path = os.path.join(dirpath, name)
            rel = os.path.relpath(abs_path, repo_path).replace(os.sep, "/")
            text, reason = read_text(abs_path)
            if text is None:
                print(f"skip {key!r}:{rel} ({reason})", file=sys.stderr)
                continue
            hashes = window_hashes(normalised_lines(text))
            if hashes:
                results.append((rel, hashes))
    return results


def head_commit(repo_path, key):
    try:
        proc = subprocess.run(
            ["git", "-C", repo_path, "rev-parse", "--verify", "HEAD"],
            capture_output=True, text=True, timeout=20, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise InputError(f"repo {key!r}: git lookup failed: {exc}")
    commit = proc.stdout.strip()
    if proc.returncode != 0 or not commit:
        raise InputError(f"repo {key!r}: cannot read HEAD commit")
    return commit


def repo_url(key):
    name = key.split("@", 1)[0]
    if name.count("/") != 1 or name.startswith("local/"):
        raise InputError(f"repo {key!r}: public repo has no GitHub owner/name")
    return f"https://github.com/{name}"


def write_atomic(path, payload):
    out_dir = os.path.dirname(path)
    fd, tmp = tempfile.mkstemp(dir=out_dir, prefix="." + os.path.basename(path) + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, sort_keys=True)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def build(repos):
    private_hashes = set()
    public_entries = []
    for key in sorted(repos):
        entry = repos[key]
        path = entry["path"]
        if not isinstance(path, str) or not os.path.isdir(path):
            raise InputError(f"repo {key!r}: path is not a directory")
        files = scan_repo(path, key)
        if entry["visibility"] == "public":
            url = repo_url(key)
            commit = head_commit(path, key)
            for rel, hashes in files:
                public_entries.append({
                    "repo_url": url,
                    "path": rel,
                    "commit": commit,
                    "licence": None,
                    "hashes": hashes,
                })
        else:
            for _rel, hashes in files:
                private_hashes.update(hashes)
    return sorted(private_hashes), public_entries


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build fingerprint indexes (one-shot).")
    parser.add_argument("input", help="path to repo_visibility.json")
    parser.add_argument("--out-dir", default=None, help="default: directory of the input file")
    args = parser.parse_args(argv)

    try:
        repos = load_repos(args.input)
        private_hashes, public_entries = build(repos)
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    out_dir = os.path.abspath(args.out_dir or os.path.dirname(os.path.abspath(args.input)))
    write_atomic(os.path.join(out_dir, PRIVATE_OUT), private_hashes)
    write_atomic(os.path.join(out_dir, PUBLIC_OUT), public_entries)
    print(f"wrote {len(private_hashes)} private hashes, {len(public_entries)} public file entries")
    if any(e["licence"] is None for e in public_entries):
        print("note: repo_visibility.json has no licence field; public licence is null", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
