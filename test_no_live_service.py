"""Guard: no test may reach the live agent-manager dashboard.

Importing this module (a whole-suite run does, and the test modules that used to reach the dashboard import it) makes any attempt to open a
socket to the dashboard's port 7420 raise LiveServiceReached. It derives from BaseException so a broad `except Exception` in the code under
test cannot swallow it, and unittest records it as an error, so the run is not OK. The attempt is refused before any packet is sent.

Tests reach the internal API through a fake: patch `requests.request` (what internal_api_client._request calls) or the internal_api_client function.

Run: .venv/bin/python -m unittest test_no_live_service -v
"""
import socket
import unittest

LIVE_DASHBOARD_PORT = 7420


class LiveServiceReached(BaseException):
    """A test tried to open a connection to the live dashboard."""


def _is_live(address):
    return isinstance(address, tuple) and len(address) >= 2 and address[1] == LIVE_DASHBOARD_PORT


def _guard(real):
    def guarded(self, address, *args, **kwargs):
        if _is_live(address):
            raise LiveServiceReached(f"a test tried to connect to the live dashboard at {address[0]}:{address[1]}; inject a fake client instead")
        return real(self, address, *args, **kwargs)
    guarded._is_live_service_guard = True
    return guarded


for _name in ("connect", "connect_ex"):
    if not getattr(getattr(socket.socket, _name), "_is_live_service_guard", False):
        setattr(socket.socket, _name, _guard(getattr(socket.socket, _name)))


class LiveServiceGuardTest(unittest.TestCase):
    def test_a_connection_to_the_dashboard_port_is_refused(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.addCleanup(s.close)
        with self.assertRaises(LiveServiceReached):
            s.connect(("127.0.0.1", LIVE_DASHBOARD_PORT))
        with self.assertRaises(LiveServiceReached):
            s.connect_ex(("localhost", LIVE_DASHBOARD_PORT))

    def test_a_requests_call_to_the_dashboard_is_refused_and_not_swallowed_by_the_client(self):
        import internal_api_client
        from unittest import mock
        with mock.patch.dict("os.environ", {"AGENT_MANAGER_INTERNAL_TOKEN": "tok"}):
            with self.assertRaises(LiveServiceReached):
                internal_api_client.preempt()

    def test_a_broad_except_in_the_code_under_test_cannot_swallow_it(self):
        self.assertFalse(issubclass(LiveServiceReached, Exception))
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.addCleanup(s.close)
        with self.assertRaises(LiveServiceReached):
            try:
                s.connect(("127.0.0.1", LIVE_DASHBOARD_PORT))
            except Exception:
                self.fail("the guard error was caught by except Exception")

    def test_another_port_is_not_touched_by_the_guard(self):
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.addCleanup(server.close)
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.addCleanup(client.close)
        client.connect(server.getsockname())


if __name__ == "__main__":
    unittest.main()
