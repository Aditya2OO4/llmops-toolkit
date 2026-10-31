"""G0: the SDK adds an anonymous visitor id to request spans and never sends the raw IP or UA."""

from __future__ import annotations

from fastapi.testclient import TestClient

from llmops_toolkit.instrumentation.client_id import client_attrs, ua_family
from tests.test_instrumentation import build_app, flush, sdk  # noqa: F401 - sdk is a fixture

UA = b"Mozilla/5.0 (X11; Linux x86_64) Firefox/130.0"


def scope(ip: str = "203.0.113.7", ua: bytes = UA) -> dict:
    return {"client": (ip, 5000), "headers": [(b"user-agent", ua)]}


def test_same_visitor_same_id_and_nothing_raw_in_it():
    a = client_attrs(scope(), salt="s")
    assert a == client_attrs(scope(), salt="s")
    assert a["client.id"].startswith("c_") and len(a["client.id"]) == 14
    assert "203" not in a["client.id"] and "Firefox" not in str(a)
    assert a["client.ua_family"] == "browser"


def test_same_network_prefix_same_client_other_network_or_agent_differs():
    base = client_attrs(scope(), salt="s")["client.id"]
    assert client_attrs(scope("203.0.113.200"), salt="s")["client.id"] == base  # same /24
    assert client_attrs(scope("198.51.100.7"), salt="s")["client.id"] != base
    assert client_attrs(scope(ua=b"curl/8.0"), salt="s")["client.id"] != base
    assert client_attrs(scope(), salt="other")["client.id"] != base  # salted per app


def test_ua_families_are_a_small_fixed_set():
    assert ua_family("Mozilla/5.0 AppleWebKit Chrome/120") == "browser"
    assert ua_family("curl/8.4.0") == "tool" and ua_family("python-requests/2.31") == "tool"
    assert ua_family("Mozilla/5.0 (compatible; GPTBot/1.1)") == "GPTBot"
    assert ua_family("Mozilla/5.0 ChatGPT-User/1.0") == "ChatGPT-User"
    assert ua_family("Mozilla/5.0 (compatible; SomeBot/2.0)") == "crawler"
    assert ua_family("") == "other"


def test_broken_scope_gives_nothing_and_never_raises():
    assert client_attrs({"client": 5, "headers": None}) in ({}, {"client.id": "c_" + "0" * 12})
    assert client_attrs({}).get("client.ua_family") == "other"


def test_request_span_carries_client_attrs(sdk):  # noqa: F811
    TestClient(build_app()).get("/items/1", headers={"user-agent": "curl/8.4.0"})
    (http,) = [e for e in flush(sdk) if e["type"] == "span" and e["kind"] == "http_server"]
    assert http["attrs"]["client.ua_family"] == "tool"
    assert http["attrs"]["client.id"].startswith("c_")
    assert "testclient" not in str(http["attrs"]) and "curl" not in str(http["attrs"])


def test_switched_off_adds_nothing(sdk):  # noqa: F811
    from llmops_toolkit import _runtime

    _runtime.get().settings.guard_client_id = False
    TestClient(build_app()).get("/items/1")
    (http,) = [e for e in flush(sdk) if e["type"] == "span" and e["kind"] == "http_server"]
    assert not any(k.startswith("client.") for k in http["attrs"])
