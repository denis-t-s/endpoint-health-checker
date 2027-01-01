"""Shared test fixtures: a tiny local HTTP server so the tests never touch the internet."""

import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - the name is dictated by BaseHTTPRequestHandler
        routes = {
            "/ok": (200, b"hello from the test server"),
            "/error": (500, b"boom"),
        }
        if self.path == "/slow":
            time.sleep(0.4)
            code, body = 200, b"slow but fine"
        else:
            code, body = routes.get(self.path, (404, b"not found"))
        try:
            self.send_response(code)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass  # the client gave up (timeout test) - nothing to do

    def log_message(self, *args):  # keep the pytest output quiet
        pass


@pytest.fixture(scope="session")
def base_url():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)  # port 0 = pick a free port
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


@pytest.fixture(autouse=True)
def _no_proxy_for_localhost(monkeypatch):
    # requests honours proxy environment variables; local test traffic must bypass them.
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
