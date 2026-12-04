"""GPU arbiter lease helper for the chat plugin.

Lease(class_name) is a context manager. On enter it runs
    node <core>/scripts/gpu-arbiter-cli.js acquire <class_name>
and keeps the lease id printed on stdout. On exit, normal or exceptional, it runs
    node <core>/scripts/gpu-arbiter-cli.js release <lease_id>
where <core> is the directory named by the AGENT_MANAGER_CORE_REPO_ROOT environment
variable. The variable is read when the lease is entered, not at import time.

This module only manages leases. It does not talk to Ollama.
"""
import contextlib
import logging
import os
import subprocess

_log = logging.getLogger(__name__)

CORE_ROOT_ENV = "AGENT_MANAGER_CORE_REPO_ROOT"
CLI_RELATIVE_PATH = os.path.join("scripts", "gpu-arbiter-cli.js")
CLI_TIMEOUT_SECONDS = 60


def _cli_path():
    root = os.environ.get(CORE_ROOT_ENV, "").strip()
    if not root:
        raise RuntimeError(f"{CORE_ROOT_ENV} is not set; cannot locate gpu-arbiter-cli.js")
    cli = os.path.join(root, CLI_RELATIVE_PATH)
    if not os.path.isfile(cli):
        raise RuntimeError(f"gpu-arbiter-cli.js not found at {cli}")
    return cli


def _run_cli(cli, *args):
    return subprocess.run(
        ["node", cli, *args],
        capture_output=True,
        text=True,
        timeout=CLI_TIMEOUT_SECONDS,
    )


def _release_quietly(cli, lease_id):
    """Release on the error path. Log any failure but never raise over the body's exception."""
    try:
        proc = _run_cli(cli, "release", lease_id)
    except Exception:
        _log.exception("gpu-arbiter release %s failed", lease_id)
        return
    if proc.returncode != 0:
        _log.error("gpu-arbiter release %s failed rc=%s: %s",
                   lease_id, proc.returncode, (proc.stderr or "").strip())


@contextlib.contextmanager
def Lease(class_name):
    """Hold a GPU lease of class_name for the duration of the with-block."""
    cli = _cli_path()
    proc = _run_cli(cli, "acquire", class_name)
    if proc.returncode != 0:
        raise RuntimeError(
            f"gpu-arbiter acquire {class_name} failed rc={proc.returncode}: "
            f"{(proc.stderr or '').strip()}"
        )
    lease_id = (proc.stdout or "").strip()
    if not lease_id:
        raise RuntimeError(f"gpu-arbiter acquire {class_name} returned no lease id")

    try:
        yield lease_id
    except BaseException:
        _release_quietly(cli, lease_id)
        raise

    proc = _run_cli(cli, "release", lease_id)
    if proc.returncode != 0:
        raise RuntimeError(
            f"gpu-arbiter release {lease_id} failed rc={proc.returncode}: "
            f"{(proc.stderr or '').strip()}"
        )
