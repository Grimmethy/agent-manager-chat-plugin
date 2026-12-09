import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_MODULE_NAMES = ("claude_client", "config", "app")
_ABSENT = object()


class ClaudeClientConfigImportTest(unittest.TestCase):
    def setUp(self):
        # Save the current state so other test modules are unaffected.
        self._saved = {name: sys.modules.get(name, _ABSENT) for name in _MODULE_NAMES}
        for name in ("claude_client", "config"):
            sys.modules.pop(name, None)
        # Any `import app` from here on raises ImportError.
        sys.modules["app"] = None

    def tearDown(self):
        for name, saved in self._saved.items():
            if saved is _ABSENT:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = saved

    def test_claude_client_takes_core_repo_root_from_config(self):
        import claude_client
        import config

        self.assertIs(claude_client.CORE_REPO_ROOT, config.CORE_REPO_ROOT)

    def _import_config(self, env_value):
        sys.modules.pop("config", None)
        env = {"AGENT_MANAGER_CORE_REPO_ROOT": env_value} if env_value is not None else {}
        with mock.patch.dict(os.environ, env):
            if env_value is None:
                os.environ.pop("AGENT_MANAGER_CORE_REPO_ROOT", None)
            import config
        return config

    def test_core_repo_root_honours_env_override(self):
        d = tempfile.mkdtemp()
        cfg = self._import_config(d)
        self.assertEqual(cfg.CORE_REPO_ROOT, Path(d).resolve())

    def test_core_repo_root_is_absolute_when_env_is_relative(self):
        cfg = self._import_config("relative-core-root")
        self.assertTrue(cfg.CORE_REPO_ROOT.is_absolute())
        self.assertEqual(cfg.CORE_REPO_ROOT, Path("relative-core-root").resolve())

    def test_core_repo_root_default_is_named_agent_manager(self):
        cfg = self._import_config(None)
        self.assertTrue(cfg.CORE_REPO_ROOT.is_absolute())
        self.assertEqual(cfg.CORE_REPO_ROOT.name, "agent-manager")

    def test_claude_client_js_is_under_core_repo_root(self):
        d = tempfile.mkdtemp()
        sys.modules.pop("config", None)
        with mock.patch.dict(os.environ, {"AGENT_MANAGER_CORE_REPO_ROOT": d}):
            import claude_client
        root = Path(d).resolve()
        self.assertEqual(claude_client.CORE_REPO_ROOT, root)
        self.assertEqual(claude_client.CLAUDE_CLIENT_JS, root / "src" / "claude-client.js")


if __name__ == "__main__":
    unittest.main()
