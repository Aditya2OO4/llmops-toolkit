"""review-1 F-024: the webhook goes to the address that passed the check, not to a new lookup."""

from __future__ import annotations

import socket

import httpx

from llmops_server.config import ServerSettings
from llmops_server.notify import channels

PUBLIC, PRIVATE = "93.184.216.34", "127.0.0.1"


def answer(*ips: str):
    """A fake getaddrinfo that gives each call the next address (a name that changes its answer)."""
    calls: list[tuple] = []
    queue = list(ips)

    def getaddrinfo(host, port, *a, **kw):
        calls.append((host, port))
        ip = queue.pop(0) if len(queue) > 1 else queue[0]
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))]

    return getaddrinfo, calls


def sender(monkeypatch, *ips: str, url="https://hooks.example.com/in", **cfg):
    getaddrinfo, calls = answer(*ips)
    monkeypatch.setattr(channels.socket, "getaddrinfo", getaddrinfo)
    seen: list[httpx.Request] = []
    client = httpx.Client(
        transport=httpx.MockTransport(lambda r: seen.append(r) or httpx.Response(200))
    )
    result = channels.send_webhook(url, "s", {"a": 1}, ServerSettings(**cfg), client)
    return result, seen, calls


def test_request_goes_to_the_checked_address_with_the_original_name(monkeypatch):
    result, seen, calls = sender(monkeypatch, PUBLIC, PRIVATE)  # the name would answer private next
    assert result == "" and len(seen) == 1
    request = seen[0]
    assert request.url.host == PUBLIC and request.url.path == "/in"
    assert request.headers["host"] == "hooks.example.com"
    assert request.extensions["sni_hostname"] == "hooks.example.com"  # TLS checks the real name
    assert len(calls) == 1  # looked up once; the request did not resolve the name again


def test_a_private_answer_is_refused_and_nothing_is_sent(monkeypatch):
    result, seen, _ = sender(monkeypatch, "10.0.0.5")
    assert "private" in result and seen == []


def test_port_user_info_and_ipv6_are_kept(monkeypatch):
    url, headers, ext = channels.pinned_request("https://u:p@hooks.example.com:8443/x?a=1", PUBLIC)
    assert url == f"https://u:p@{PUBLIC}:8443/x?a=1"
    assert headers == {"Host": "hooks.example.com:8443"} and ext == {
        "sni_hostname": "hooks.example.com"
    }
    assert (
        channels.pinned_request("http://h.example.com/x", "2606:4700::1")[0]
        == "http://[2606:4700::1]/x"
    )


def test_default_port_follows_the_scheme_for_the_lookup(monkeypatch):
    _, _, calls = sender(monkeypatch, PUBLIC, url="http://hooks.example.com/in")
    assert calls == [("hooks.example.com", 80)]


def test_private_addresses_allowed_means_no_pinning_and_no_lookup(monkeypatch):
    result, seen, calls = sender(
        monkeypatch, PRIVATE, url="http://my-host.internal:9000/in", notify_allow_private=True
    )
    assert result == "" and calls == []
    assert str(seen[0].url) == "http://my-host.internal:9000/in"
    assert "sni_hostname" not in seen[0].extensions
