import sys
import unittest
from unittest import mock

_MODULE_NAMES = ("model_stats_client", "config", "app")
_ABSENT = object()


class ModelStatsClientConfigImportTest(unittest.TestCase):
    def setUp(self):
        # Save the current state so other test modules are unaffected.
        self._saved = {name: sys.modules.get(name, _ABSENT) for name in _MODULE_NAMES}
        for name in ("model_stats_client", "config"):
            sys.modules.pop(name, None)
        # Any `import app` from here on raises ImportError.
        sys.modules["app"] = None

    def tearDown(self):
        for name, saved in self._saved.items():
            if saved is _ABSENT:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = saved

    def test_imports_without_importing_app(self):
        import model_stats_client

        self.assertTrue(hasattr(model_stats_client, "MODEL_STATS_DB_JS"))

    def test_db_js_path_is_under_config_core_repo_root(self):
        import config
        import model_stats_client

        self.assertEqual(
            model_stats_client.MODEL_STATS_DB_JS,
            config.CORE_REPO_ROOT / "src" / "model-stats-db.js",
        )

    def test_record_outcome_calls_node_with_record_outcome_event(self):
        import model_stats_client

        with mock.patch.object(model_stats_client, "run_node_with_tempfile") as run:
            model_stats_client.record_outcome("call-1", "approved")

        run.assert_called_once()
        args = run.call_args.args
        self.assertEqual(args[0], model_stats_client.MODEL_STATS_DB_JS)
        self.assertEqual(args[1], ["record-outcome"])
        self.assertEqual(args[2]["callId"], "call-1")
        self.assertEqual(args[2]["outcome"], "approved")
        self.assertEqual(args[3], 15)


if __name__ == "__main__":
    unittest.main()
