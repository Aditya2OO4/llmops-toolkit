"""review-1 F-024 against a real TLS server: the pinned webhook (connect to the checked IP) still
sends SNI for the original name and verifies the certificate for that name, not for the IP.

The server runs on 127.0.0.1 with a certificate from a test CA (trustme); the lookup is replaced so
the name "passes" the private-address check and is pinned to 127.0.0.1. Everything after that is
the production path: httpx's default client, real TLS, real certificate checks.
"""

from __future__ import annotations

import ssl
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import trustme

from llmops_server.config import ServerSettings
from llmops_server.notify import channels

NAME = "hooks.example.test"


@contextmanager
def https_server(ca: trustme.CA, cert_name: str) -> Iterator[tuple[int, dict]]:
    seen: dict = {"sni": [], "requests": []}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802 (http.server API)
            body = self.rfile.read(int(self.headers["Content-Length"]))
            seen["requests"].append((self.path, dict(self.headers), body))
            self.send_response(204)
            self.end_headers()

        def log_message(self, *args) -> None:
            pass

    ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ca.issue_cert(cert_name).configure_cert(ctx)
    ctx.sni_callback = lambda sock, name, _ctx: seen["sni"].append(name)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.socket = ctx.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_address[1], seen
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.fixture
def ca(monkeypatch, tmp_path) -> trustme.CA:
    """A test CA the default httpx client trusts (SSL_CERT_FILE), and NAME pinned to 127.0.0.1."""
    ca = trustme.CA()
    pem = tmp_path / "ca.pem"
    ca.cert_pem.write_to_path(str(pem))
    monkeypatch.setenv("SSL_CERT_FILE", str(pem))
    monkeypatch.setattr(channels, "resolve_webhook", lambda url, allow: ("", "127.0.0.1"))
    return ca


def send(port: int) -> str:
    url = f"https://{NAME}:{port}/in"
    return channels.send_webhook(url, "s3cret", {"a": 1}, ServerSettings())


def test_pinned_webhook_is_delivered_over_tls_for_the_original_name(ca):
    with https_server(ca, NAME) as (port, seen):
        assert send(port) == ""
    assert seen["sni"] == [NAME]  # SNI names the host, not the IP
    [(path, headers, body)] = seen["requests"]
    assert path == "/in"
    assert headers["Host"] == f"{NAME}:{port}"
    assert headers["X-Llmops-Signature"].startswith("sha256=")
    assert body == b'{"a":1}'


def test_certificate_for_another_name_is_refused(ca):
    with https_server(ca, "other.example.test") as (port, seen):
        result = send(port)
    assert result.startswith("The webhook could not be reached")
    assert seen["requests"] == []


def test_certificate_for_the_ip_alone_is_refused(ca):
    """The pinned URL holds 127.0.0.1; a certificate for that IP must not pass for NAME."""
    with https_server(ca, "127.0.0.1") as (port, seen):
        result = send(port)
    assert result.startswith("The webhook could not be reached")
    assert seen["requests"] == []


def test_untrusted_certificate_is_refused(ca, monkeypatch):
    monkeypatch.delenv("SSL_CERT_FILE")  # back to the public roots (certifi)
    with https_server(ca, NAME) as (port, seen):
        result = send(port)
    assert result.startswith("The webhook could not be reached")
    assert seen["requests"] == []
