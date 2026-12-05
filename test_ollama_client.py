"""ollama_client.generate must never make Ollama reload the model: same num_ctx as the pipeline lanes, and a never-expire keep_alive."""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ollama_client  # noqa: E402
import _gpu_arbiter  # noqa: E402


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _call(env):
    seen = {}

    def fake_urlopen(req, timeout=None):
        seen["body"] = json.loads(req.data.decode("utf-8"))
        return _Resp(json.dumps({"response": "ok"}).encode("utf-8"))

    base = {k: v for k, v in os.environ.items() if k != "AGENT_MANAGER_LANE_NUM_CTX"}
    # Set up AGENT_MANAGER_CORE_REPO_ROOT for _gpu_arbiter.Lease
    tmp = tempfile.TemporaryDirectory()
    os.makedirs(os.path.join(tmp.name, "scripts"))
    # Stub gpu-arbiter-cli.js: acquire outputs a lease ID, release does nothing
    with open(os.path.join(tmp.name, "scripts", "gpu-arbiter-cli.js"), "w") as f:
        f.write("""#!/usr/bin/env node
const args = process.argv.slice(2);
if (args[0] === 'acquire') {
    process.stdout.write('lease-1\\n');
}
""")
    base["AGENT_MANAGER_CORE_REPO_ROOT"] = tmp.name

    with mock.patch.dict(os.environ, {**base, **env}, clear=True), mock.patch("urllib.request.urlopen", fake_urlopen):
        ollama_client.generate("hi")
    tmp.cleanup()
    return seen["body"]


class OllamaClientPinning(unittest.TestCase):
    def test_default_matches_pipeline_pin_and_never_expires(self):
        body = _call({"LOCAL_MODEL": "m"})
        self.assertEqual(body["options"]["num_ctx"], 49152)
        self.assertEqual(body["keep_alive"], "8760h")

    def test_lane_env_overrides_num_ctx(self):
        self.assertEqual(_call({"LOCAL_MODEL": "m", "AGENT_MANAGER_LANE_NUM_CTX": "32768"})["options"]["num_ctx"], 32768)

    def test_bad_lane_env_falls_back_to_default(self):
        for bad in ("", "abc", "0", "-5"):
            self.assertEqual(_call({"LOCAL_MODEL": "m", "AGENT_MANAGER_LANE_NUM_CTX": bad})["options"]["num_ctx"], 49152, bad)


class OllamaClientArbiterHeader(unittest.TestCase):
    """FF-1: generate() must label every Ollama request with X-Arbiter-Class."""

    def _capture_request(self, env):
        """Run generate() and return both the request object and the parsed body."""
        seen = {}

        def fake_urlopen(req, timeout=None):
            seen["req"] = req
            seen["body"] = json.loads(req.data.decode("utf-8"))
            return _Resp(json.dumps({"response": "ok"}).encode("utf-8"))

        base = {k: v for k, v in os.environ.items() if k not in ("AGENT_MANAGER_LANE_NUM_CTX", "OLLAMA_ARBITER_CLASS")}
        # Set up AGENT_MANAGER_CORE_REPO_ROOT for _gpu_arbiter.Lease
        tmp = tempfile.TemporaryDirectory()
        os.makedirs(os.path.join(tmp.name, "scripts"))
        with open(os.path.join(tmp.name, "scripts", "gpu-arbiter-cli.js"), "w") as f:
            f.write("""#!/usr/bin/env node
const args = process.argv.slice(2);
if (args[0] === 'acquire') {
    process.stdout.write('lease-1\\n');
}
""")
        base["AGENT_MANAGER_CORE_REPO_ROOT"] = tmp.name

        with mock.patch.dict(os.environ, {**base, **env}, clear=True), mock.patch("urllib.request.urlopen", fake_urlopen):
            ollama_client.generate("hi")
        tmp.cleanup()
        return seen["req"], seen["body"]

    def test_default_header_value(self):
        """No env var -> header is 'interactive'."""
        req, _ = self._capture_request({"LOCAL_MODEL": "m"})
        # urllib.request.Request normalises header names to title-case on the wire
        # but stores them lowercase in req.headers; check the dict directly.
        headers = {k.lower(): v for k, v in req.headers.items()}
        self.assertEqual(headers.get("x-arbiter-class"), "interactive")

    def test_env_var_override(self):
        """OLLAMA_ARBITER_CLASS=custom -> header value is 'custom'."""
        req, _ = self._capture_request({"LOCAL_MODEL": "m", "OLLAMA_ARBITER_CLASS": "custom"})
        headers = {k.lower(): v for k, v in req.headers.items()}
        self.assertEqual(headers.get("x-arbiter-class"), "custom")

    def test_empty_env_var_suppresses_header(self):
        """OLLAMA_ARBITER_CLASS='' -> no X-Arbiter-Class header sent."""
        req, _ = self._capture_request({"LOCAL_MODEL": "m", "OLLAMA_ARBITER_CLASS": ""})
        headers = {k.lower(): v for k, v in req.headers.items()}
        self.assertNotIn("x-arbiter-class", headers)

    def test_body_unchanged_with_header(self):
        """Adding the header must not alter the pinned num_ctx/keep_alive or prompt shape."""
        _, body = self._capture_request({"LOCAL_MODEL": "m"})
        self.assertEqual(body["options"]["num_ctx"], 49152)
        self.assertEqual(body["keep_alive"], "8760h")
        self.assertEqual(body["prompt"], "hi")
        self.assertEqual(body["stream"], False)
        self.assertEqual(body["model"], "m")

    def test_server_ignores_header_succeeds(self):
        """A real HTTP server that does not act on the header still gets a successful response."""
        import http.server
        import threading

        class _Handler(http.server.BaseHTTPRequestHandler):
            seen_headers = None

            def do_POST(self):
                _Handler.seen_headers = dict(self.headers)
                length = int(self.headers.get("Content-Length", 0))
                _ = self.rfile.read(length)
                # Deliberately ignore X-Arbiter-Class -- just reply 200.
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"response": "from-server"}).encode("utf-8"))

            def log_message(self, *_a, **_kw):
                pass

        httpd = http.server.HTTPServer(("127.0.0.1", 0), _Handler)
        port = httpd.server_address[1]
        thread = threading.Thread(target=httpd.serve_forever)
        thread.daemon = True
        thread.start()
        try:
            # Set up AGENT_MANAGER_CORE_REPO_ROOT for _gpu_arbiter.Lease
            tmp = tempfile.TemporaryDirectory()
            os.makedirs(os.path.join(tmp.name, "scripts"))
            with open(os.path.join(tmp.name, "scripts", "gpu-arbiter-cli.js"), "w") as f:
                f.write("""#!/usr/bin/env node
const args = process.argv.slice(2);
if (args[0] === 'acquire') {
    process.stdout.write('lease-1\\n');
}
""")
            env = {
                "OLLAMA_URL": f"http://127.0.0.1:{port}",
                "OLLAMA_ARBITER_CLASS": "labeled",
                "LOCAL_MODEL": "m",
                "AGENT_MANAGER_CORE_REPO_ROOT": tmp.name,
            }
            with mock.patch.dict(os.environ, env, clear=True):
                result = ollama_client.generate("probe")
            tmp.cleanup()
            self.assertEqual(result["response"], "from-server")
            # Confirm the header was actually transmitted (server saw it, chose to ignore).
            self.assertEqual(_Handler.seen_headers.get("X-Arbiter-Class"), "labeled")
        finally:
            httpd.shutdown()


def _completed(rc=0, out="", err=""):
    return subprocess.CompletedProcess(args=[], returncode=rc, stdout=out, stderr=err)


class GpuArbiterLease(unittest.TestCase):
    """_gpu_arbiter.Lease unit tests. subprocess.run is mocked, so no node or arbiter is needed."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        os.makedirs(os.path.join(tmp.name, "scripts"))
        self.cli = os.path.join(tmp.name, "scripts", "gpu-arbiter-cli.js")
        with open(self.cli, "w") as f:
            f.write("// stub\n")
        env_patch = mock.patch.dict(os.environ, {"AGENT_MANAGER_CORE_REPO_ROOT": tmp.name})
        env_patch.start()
        self.addCleanup(env_patch.stop)

    def _patched_run(self, side_effect):
        patcher = mock.patch("_gpu_arbiter.subprocess.run", side_effect=side_effect)
        run = patcher.start()
        self.addCleanup(patcher.stop)
        return run

    def test_acquire_yields_lease_id_then_releases(self):
        run = self._patched_run([_completed(out="lease-42\n"), _completed()])
        with _gpu_arbiter.Lease("interactive") as lease_id:
            self.assertEqual(lease_id, "lease-42")
            self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_count, 2)
        self.assertEqual(run.call_args_list[0].args[0], ["node", self.cli, "acquire", "interactive"])
        self.assertEqual(run.call_args_list[1].args[0], ["node", self.cli, "release", "lease-42"])

    def test_acquire_failure_raises_and_never_releases(self):
        run = self._patched_run([_completed(rc=1, err="busy")])
        with self.assertRaises(RuntimeError):
            with _gpu_arbiter.Lease("audit"):
                self.fail("body must not run when acquire fails")
        self.assertEqual(run.call_count, 1)

    def test_body_exception_releases_and_propagates(self):
        run = self._patched_run([_completed(out="L1"), _completed()])
        with self.assertRaises(ValueError):
            with _gpu_arbiter.Lease("draft"):
                raise ValueError("boom")
        self.assertEqual(run.call_count, 2)
        self.assertEqual(run.call_args_list[-1].args[0], ["node", self.cli, "release", "L1"])

    def test_release_failure_does_not_mask_body_exception(self):
        run = self._patched_run([_completed(out="L2"), _completed(rc=3, err="nope")])
        with self.assertRaises(ValueError):
            with _gpu_arbiter.Lease("draft"):
                raise ValueError("body")
        self.assertEqual(run.call_count, 2)

    def test_release_failure_on_clean_exit_raises(self):
        self._patched_run([_completed(out="L3"), _completed(rc=3, err="nope")])
        with self.assertRaises(RuntimeError):
            with _gpu_arbiter.Lease("interactive"):
                pass

    def test_empty_env_var_raises_without_running_cli(self):
        run = self._patched_run([])
        with mock.patch.dict(os.environ, {"AGENT_MANAGER_CORE_REPO_ROOT": ""}):
            with self.assertRaises(RuntimeError):
                with _gpu_arbiter.Lease("interactive"):
                    pass
        run.assert_not_called()

    def test_unset_env_var_raises_without_running_cli(self):
        run = self._patched_run([])
        with mock.patch.dict(os.environ):
            os.environ.pop("AGENT_MANAGER_CORE_REPO_ROOT", None)
            with self.assertRaises(RuntimeError):
                with _gpu_arbiter.Lease("interactive"):
                    pass
        run.assert_not_called()

    def test_missing_cli_file_raises_without_running_cli(self):
        os.remove(self.cli)
        run = self._patched_run([])
        with self.assertRaises(RuntimeError):
            with _gpu_arbiter.Lease("interactive"):
                pass
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
