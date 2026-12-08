import sys
import unittest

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


if __name__ == "__main__":
    unittest.main()
