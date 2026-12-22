#!/usr/bin/env python3
'''Build the private-code index that outgoing_filter reads: hashes of every run of WINDOW words in every tracked text file of
every repo not confirmed public, less every run that a public repo has already published (owner decision 2026-12-21: words that
are already in a public repo are not private). Published means the files on the remote's default branch, fetched now: never the
working tree, unpushed commits, other branches or untracked files. Stores hashes only, never text. Fails closed: a repo whose
visibility cannot be confirmed counts as private, a public repo whose remote cannot be read subtracts nothing, and an index
with no hashes is never written.

    python3 build_outgoing_fingerprints.py --repos-root DIR [--out FILE]
'''
import argparse
import os
import re
import sqlite3
import subprocess
import sys

import outgoing_filter as of
from build_fingerprints import MAX_FILE_BYTES  # the size limit of the older index builder

WINDOW = 8  # words; the window the filter's own tests use (tests/test_outgoing_filter.py)
SUFFIXES = ('.py', '.js', '.mjs', '.ts', '.tsx', '.rs', '.sh', '.md', '.toml', '.html', '.css')


def _git(repo, *args):
    return subprocess.run(['git', '-C', repo, *args], capture_output=True, text=True, timeout=20).stdout


def is_public(repo):
    '''True only when GitHub itself answers that the origin repo is public.'''
    m = re.search(r'github\.com[:/]([^/]+/[^/]+?)(?:\.git)?/?$', _git(repo, 'remote', 'get-url', 'origin').strip())
    if not m:
        return False
    try:
        out = subprocess.run(['gh', 'repo', 'view', m.group(1), '--json', 'visibility', '-q', '.visibility'],
                             capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return out.returncode == 0 and out.stdout.strip() == 'PUBLIC'


def _read_git(repo, *args, data=None):
    '''Run git for the published side: bytes out, raises on any failure. Replace refs are ignored: they are local only.'''
    env = dict(os.environ, GIT_NO_REPLACE_OBJECTS='1', GIT_TERMINAL_PROMPT='0')
    command = ['git', '-C', repo, '-c', 'gc.auto=0', '-c', 'maintenance.auto=false', *args]
    return subprocess.run(command, input=data, capture_output=True, timeout=120, check=True, env=env).stdout


def _keys(text):
    return [(of.index_key(digest),) for digest, _, _ in of.window_hashes(text, WINDOW)]


def published_keys(repo):
    '''Index keys of every window in the files of the remote's default branch. Raises when the remote cannot be read.'''
    head = _read_git(repo, 'ls-remote', '--symref', 'origin', 'HEAD').decode()
    branch = re.search(r'^ref: refs/heads/(\S+)\s+HEAD$', head, re.M)
    commit = re.search(r'^([0-9a-f]{40,64})\s+HEAD$', head, re.M)
    if not branch or not commit:
        raise ValueError('the remote names no default branch')
    name = branch.group(1)
    _read_git(repo, 'fetch', '--quiet', '--no-tags', 'origin', f'+refs/heads/{name}:refs/remotes/origin/{name}')
    blobs = []
    # The commit the remote just named, not the local ref.
    for entry in _read_git(repo, 'ls-tree', '-r', '-z', '-l', commit.group(1)).split(b'\0'):
        if not entry:
            continue
        meta, path = entry.split(b'\t', 1)
        mode, kind, sha, size = meta.split()
        if (kind == b'blob' and mode.startswith(b'100') and path.decode(errors='replace').endswith(SUFFIXES)
                and int(size) <= MAX_FILE_BYTES):
            blobs.append(sha)
    out = _read_git(repo, 'cat-file', '--batch', data=b''.join(sha + b'\n' for sha in blobs))
    keys, at = set(), 0
    for _sha in blobs:
        end = out.index(b'\n', at)
        size = int(out[at:end].split()[2])
        keys.update(_keys(out[end + 1:end + 1 + size].decode('utf-8', errors='replace')))
        at = end + 1 + size + 1
    return keys


def build(repos_root, out_path, public=is_public, stats=None):
    '''Write the index and return (private repos read, hashes stored). `stats`, when given, receives the subtraction counts.'''
    tmp = out_path + '.tmp'
    if os.path.exists(tmp):
        os.remove(tmp)
    db = sqlite3.connect(tmp)
    db.execute('CREATE TABLE h (k BLOB PRIMARY KEY) WITHOUT ROWID')
    db.execute('CREATE TABLE meta (window INTEGER)')
    db.execute('INSERT INTO meta VALUES (?)', (WINDOW,))
    repos = 0
    public_repos = []
    for name in sorted(os.listdir(repos_root)):
        repo = os.path.join(repos_root, name)
        if not os.path.isdir(os.path.join(repo, '.git')):
            continue
        if public(repo):
            public_repos.append(repo)
            continue
        repos += 1
        for rel in _git(repo, 'ls-files', '-z').split('\0'):
            path = os.path.join(repo, rel)
            if not rel.endswith(SUFFIXES) or not os.path.isfile(path) or os.path.getsize(path) > MAX_FILE_BYTES:
                continue
            with open(path, encoding='utf-8', errors='replace') as f:
                text = f.read()
            db.executemany('INSERT OR IGNORE INTO h VALUES (?)', _keys(text))
    # After every private repo is in, take out what is already published.
    subtracted, unreadable = 0, []
    for repo in public_repos:
        try:
            keys = published_keys(repo)
        except (OSError, ValueError, IndexError, subprocess.SubprocessError):
            unreadable.append(os.path.basename(repo))
            continue
        subtracted += db.executemany('DELETE FROM h WHERE k = ?', keys).rowcount
    if stats is not None:
        stats.update(public=len(public_repos), subtracted=subtracted, unreadable=unreadable)
    count = db.execute('SELECT COUNT(*) FROM h').fetchone()[0]
    db.commit()
    db.close()
    if not count:
        os.remove(tmp)
        raise RuntimeError('no private text found: refusing to write an empty index')
    os.chmod(tmp, 0o600)
    os.replace(tmp, out_path)
    return repos, count


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--repos-root', required=True)
    parser.add_argument('--out', default=of.FINGERPRINT_INDEX)
    args = parser.parse_args(argv)
    stats = {}
    repos, count = build(args.repos_root, args.out, stats=stats)
    print(f'indexed {count} windows from {repos} private repos')
    print(f"subtracted {stats['subtracted']} windows published by {stats['public']} public repos")
    if stats['unreadable']:
        print('nothing subtracted for (remote not readable): ' + ', '.join(stats['unreadable']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
