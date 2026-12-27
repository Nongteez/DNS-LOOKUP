"""The real curl of this computer against servers on this computer. Nothing is looked up."""

import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from dns_inspector.core.http_probe import MAX_BODY, HttpProbe
from dns_inspector.models.direct_access import Origin, Target, TechnicalResult, TlsState
from dns_inspector.platform import curl

REAL_RUN = curl.CurlRunner.run
pytestmark = pytest.mark.skipif(curl.find_curl() is None, reason="This computer has no curl")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def do_GET(self):
        self.server.seen.append((self.path, dict(self.headers)))
        if self.path == "/big":
            self.send_response(200)
            self.end_headers()
            for _ in range(400):
                try:
                    self.wfile.write(b"a" * 8192)
                except OSError:
                    return
            return
        body = b"<html><title>Local</title></html>"
        self.send_response(302 if self.path == "/go" else 200, "Fine")
        self.send_header("Location", "/elsewhere")
        self.send_header("Set-Cookie", "sid=hidden-value")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class Server(ThreadingHTTPServer):
    def handle_error(self, *_):
        pass


@pytest.fixture
def server():
    s = Server(("127.0.0.1", 0), Handler)
    s.seen = []
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()
    s.server_close()


@pytest.fixture
def ask(monkeypatch):
    monkeypatch.setattr(curl.CurlRunner, "run", REAL_RUN)

    def run(port, protocol="http", path="/", cancel=None, timeout=5):
        target = Target(0, "App", "app.example.com", path=path)
        origin = Origin("127.0.0.1", protocol, port)
        return HttpProbe().request(target, origin, timeout, cancel or threading.Event())

    return run


def test_the_origin_is_asked_with_the_name_of_the_application(server, ask):
    exchange, text = ask(server.server_port, path="/a?b=[1]")
    assert exchange.result is TechnicalResult.HTTP_RESPONSE
    assert (exchange.status, exchange.reason, exchange.title) == (200, "Fine", "Local")
    assert exchange.connected_ip == "127.0.0.1"
    assert exchange.tls is TlsState.UNUSED
    path, headers = server.seen[0]
    assert path == "/a?b=[1]"
    assert headers["Host"] == f"app.example.com:{server.server_port}"
    assert headers["User-Agent"].startswith("DNS-Inspector/")
    assert "hidden-value" not in text


def test_a_redirect_is_not_followed(server, ask):
    exchange, _ = ask(server.server_port, path="/go")
    assert exchange.status == 302 and exchange.location.endswith("/elsewhere")
    assert len(server.seen) == 1


def test_a_large_page_is_cut(server, ask):
    exchange, _ = ask(server.server_port, path="/big")
    assert exchange.result is TechnicalResult.HTTP_RESPONSE
    assert exchange.body_bytes <= MAX_BODY + 400_000
    assert exchange.notes and not exchange.body_digest


def test_a_closed_port_is_refused(ask):
    with socket.create_server(("127.0.0.1", 0)) as free:
        port = free.getsockname()[1]
    assert ask(port)[0].result is TechnicalResult.REFUSED


def test_a_silent_server_times_out_and_can_be_cancelled(ask):
    with socket.create_server(("127.0.0.1", 0)) as silent:
        port = silent.getsockname()[1]
        exchange, _ = ask(port, timeout=1)
        assert exchange.result is TechnicalResult.TIMEOUT and exchange.connected
        cancel = threading.Event()
        threading.Timer(0.3, cancel.set).start()
        started = time.monotonic()
        exchange, _ = ask(port, cancel=cancel, timeout=20)
        assert exchange.result is TechnicalResult.CANCELLED
        assert time.monotonic() - started < 5


def test_https_to_a_server_without_tls_fails_verification(server, ask):
    exchange, _ = ask(server.server_port, "https")
    assert exchange.result is TechnicalResult.TLS_FAILED
    assert exchange.tls is TlsState.FAILED
