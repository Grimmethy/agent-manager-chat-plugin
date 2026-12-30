"""Shared path constants for the Chat plugin."""
import os
from pathlib import Path

CORE_REPO_ROOT = Path(os.environ.get("AGENT_MANAGER_CORE_REPO_ROOT", "/media/model-cache/github/agent-manager")).resolve()
# The features of Feature Forge, one folder each (chat_news reads the checklists of the critical ones).
FEATURES_DIR = Path(os.environ.get("FEATURE_FORGE_FEATURES_DIR", CORE_REPO_ROOT.parent / "feature-forge" / "features"))

# Role activation ledger path. None when unset: chat_sessions then uses role-activations/ledger.jsonl under the chat storage folder.
ROLE_ACTIVATION_LEDGER = os.environ.get("AGENT_MANAGER_CHAT_ROLE_LEDGER") or None
