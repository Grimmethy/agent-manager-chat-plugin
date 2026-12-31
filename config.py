"""Shared path constants for the Chat plugin."""
import os
from pathlib import Path

CORE_REPO_ROOT = Path(os.environ.get("AGENT_MANAGER_CORE_REPO_ROOT", "/media/model-cache/github/agent-manager")).resolve()
# The features of Feature Forge, one folder each (chat_news reads the checklists of the critical ones).
FEATURES_DIR = Path(os.environ.get("FEATURE_FORGE_FEATURES_DIR", CORE_REPO_ROOT.parent / "feature-forge" / "features"))

# Role activation ledger path. None when unset: chat_sessions then uses role-activations/ledger.jsonl under the chat storage folder.
ROLE_ACTIVATION_LEDGER = os.environ.get("AGENT_MANAGER_CHAT_ROLE_LEDGER") or None

# self-update (self_update.py): limits and where the owner is told
SELF_UPDATE_DRAIN_DEADLINE_S = float(os.environ.get("AGENT_MANAGER_CHAT_UPDATE_DRAIN_S", "600"))
SELF_UPDATE_HEALTH_TIMEOUT_S = float(os.environ.get("AGENT_MANAGER_CHAT_UPDATE_HEALTH_S", "60"))
SELF_UPDATE_OWNER_CHANNEL_ID = os.environ.get("AGENT_MANAGER_CHAT_OWNER_CHANNEL_ID") or None

# Source loading: size cap (characters) and time limit (seconds) applied per source before the text reaches a chat.
SOURCE_LOAD_MAX_CHARS = int(os.environ.get("AGENT_MANAGER_CHAT_SOURCE_LOAD_MAX_CHARS", "20000"))
SOURCE_LOAD_TIMEOUT_SECONDS = float(os.environ.get("AGENT_MANAGER_CHAT_SOURCE_LOAD_TIMEOUT_S", "10"))
