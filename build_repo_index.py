#!/usr/bin/env python3
"""Build repo_visibility.json: a one-shot index of GitHub visibility for repos under a root.

Purpose
    Lists each immediate subdirectory of --root that is a git checkout, reads its
    `origin` remote, and records whether the GitHub repository is public.
    The outgoing filter reads the resulting JSON and makes no network calls.

Invocation (runs only when invoked; no timer, loop, or service)
    python3 -I build_repo_index.py --root /media/model-cache/github --output repo_visibility.json
    python3 -I build_repo_index.py --owner-list owners.json --root ... --output ...

Owner list
    JSON object {"owner/name": "public" | "private", ...} or CSV lines "owner/name,public".
    When given, it is used exclusively and no network call is made. Repos missing
    from it are recorded as "unknown".

Output schema
    {
      "generated_at": "<ISO-8601 UTC>",
      "source": "api" | "owner-list",
      "repos": {
        "<owner>/<name>": {
          "path": "<absolute path under --root>",
          "visibility": "public" | "private" | "unknown" | "error",
          "reason": "<optional string>"
        }
      }
    }
    Repos without a parseable GitHub origin are keyed "local/<directory name>" and
    recorded as "unknown".

Fail closed
    Only an explicit "public" may be treated as public. "private", "unknown" and
    "error" must all be treated as not public by the filter.

Exit status
    0 when every repo resolved to a definite result. 1 if any entry is "error".
    The file is still written in that case.
"""

import argparse
import csv
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

DEFAULT_ROOT = "/media/model-cache/github"
DEFAULT_OUTPUT = "repo_visibility.json"
API_BASE = "https://api.github.com/repos/"
TIMEOUT_SECONDS = 10
MAX_ATTEMPTS = 3
RETRYABLE_STATUS = {403, 429}
VALID_VISIBILITY = {"public", "private"}

GITHUB_REMOTE_RE = re.compile(
    r"^(?:https?://(?:[^@/]+@)?|ssh://(?:[^@/]+@)?|[^@/]+@)github\.com[/:]"
    r"(?P<owner>[A-Za-z0-9_.-]+)/(?P<name>[A-Za-z0-9_.-]+?)(?:\.git)?/?$"
)


def parse_github_remote(url):
    m = GITHUB_REMOTE_RE.match(url.strip())
    if not m:
        return None
    return f"{m.group('owner')}/{m.group('name')}"


def read_origin(repo_dir):
    """Read-only: return (origin_url, None) or (None, reason)."""
    try:
        proc = subprocess.run(
            ["git", "-C", repo_dir, "remote", "get-url", "origin"],
            capture_output=True, text=True, timeout=20, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, f"git remote lookup failed: {exc}"
    if proc.returncode != 0:
        return None, "no origin remote"
    return proc.stdout.strip(), None


def discover_repos(root):
    found = []
    for name in sorted(os.listdir(root)):
        path = os.path.join(root, name)
        if not os.path.isdir(path):
            continue
        if not os.path.exists(os.path.join(path, ".git")):
            continue
        found.append(path)
    return found


def load_owner_list(path):
    with open(path, "r", encoding="utf-8") as fh:
        text = fh.read()
    if path.lower().endswith(".json"):
        data = json.loads(text)
        if not isinstance(data, dict):
            raise ValueError("owner list JSON must be an object of owner/name -> public|private")
        items = list(data.items())
    else:
        items = []
        for row in csv.reader(text.splitlines()):
            if not row or not row[0].strip() or row[0].strip().startswith("#"):
                continue
            if len(row) < 2:
                raise ValueError(f"bad owner list row: {row!r}")
            items.append((row[0].strip(), row[1]))
    result = {}
    for key, value in items:
        value = str(value).strip().lower()
        if value not in VALID_VISIBILITY:
            raise ValueError(f"bad visibility for {key}: {value!r}")
        result[str(key).strip()] = value
    return result


def api_visibility(full_name, token):
    """Return (visibility, reason). Retries only on 403/429, bounded by MAX_ATTEMPTS."""
    url = API_BASE + full_name
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "build_repo_index"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    last_reason = "no attempt made"
    for attempt in range(MAX_ATTEMPTS):
        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            if not isinstance(body, dict):
                return "error", "unexpected response shape"
            if body.get("private") is True:
                return "private", None
            if body.get("private") is False:
                return "public", None
            return "error", "response missing private flag"
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return "unknown", "GitHub returned 404 (missing, or private without auth)"
            last_reason = f"HTTP {exc.code}"
            if exc.code not in RETRYABLE_STATUS:
                return "error", last_reason
        except (urllib.error.URLError, OSError, ValueError) as exc:
            last_reason = f"request failed: {exc}"
        if attempt + 1 < MAX_ATTEMPTS:
            time.sleep(2 ** attempt)
    return "error", last_reason


def build_index(root, owner_map, token):
    repos = {}
    for repo_dir in discover_repos(root):
        base = os.path.basename(repo_dir)
        url, err = read_origin(repo_dir)
        full_name = parse_github_remote(url) if url else None
        if full_name is None:
            reason = err or f"origin is not a github.com remote: {url}"
            repos[f"local/{base}"] = {"path": repo_dir, "visibility": "unknown", "reason": reason}
            continue
        if owner_map is not None:
            if full_name in owner_map:
                vis, reason = owner_map[full_name], None
            else:
                vis, reason = "unknown", "not in owner list"
        else:
            vis, reason = api_visibility(full_name, token)
        key = full_name if full_name not in repos else f"{full_name}@{base}"
        entry = {"path": repo_dir, "visibility": vis}
        if reason:
            entry["reason"] = reason
        repos[key] = entry
    return repos


def write_atomic(output_path, payload):
    output_path = os.path.abspath(output_path)
    out_dir = os.path.dirname(output_path)
    fd, tmp = tempfile.mkstemp(dir=out_dir, prefix=".repo_visibility.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, sort_keys=True)
            fh.write("\n")
        os.replace(tmp, output_path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build repo_visibility.json (one-shot).")
    parser.add_argument("--root", default=DEFAULT_ROOT)
    parser.add_argument("--owner-list", default=None)
    parser.add_argument("--output", default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)

    root = os.path.abspath(args.root)
    owner_map = load_owner_list(args.owner_list) if args.owner_list else None
    token = os.environ.get("GITHUB_TOKEN") or None
    source = "owner-list" if owner_map is not None else "api"

    repos = build_index(root, owner_map, token)
    payload = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": source,
        "repos": repos,
    }
    write_atomic(args.output, payload)

    errors = sum(1 for e in repos.values() if e["visibility"] == "error")
    print(f"wrote {len(repos)} repo(s) to {os.path.abspath(args.output)} (errors: {errors})")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
