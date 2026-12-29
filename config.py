"""Shared path constants for the Chat plugin."""
import os
from pathlib import Path

CORE_REPO_ROOT = Path(os.environ.get("AGENT_MANAGER_CORE_REPO_ROOT", "/media/model-cache/github/agent-manager")).resolve()

# Role activation ledger path. None when unset: chat_sessions then uses role-activations/ledger.jsonl under the chat storage folder.
ROLE_ACTIVATION_LEDGER = os.environ.get("AGENT_MANAGER_CHAT_ROLE_LEDGER") or None
