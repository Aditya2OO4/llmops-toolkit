"""review-1 F-014: the visitor-id salt is a setting, and a missing one is mentioned once."""

from __future__ import annotations

import logging

from fastapi.testclient import TestClient

from llmops_toolkit import _runtime
from llmops_toolkit.instrumentation import fastapi as sdk_fastapi
from tests.test_instrumentation import (  # noqa: F401 - sdk is a fixture
    build_app,
    flush,
    sdk,
    start,
)


def client_id(sdk, salt: str) -> str:  # noqa: F811
    start(sdk, guard_salt=salt)  # a fresh runtime with this salt
    TestClient(build_app()).get("/items/1", headers={"user-agent": "Mozilla/5.0 Firefox/130.0"})
    spans = [e for e in flush(sdk) if e["type"] == "span" and e["kind"] == "http_server"]
    return spans[-1]["attrs"]["client.id"]


def test_the_salt_comes_from_settings_so_workers_agree(sdk):  # noqa: F811
    first = client_id(sdk, "one-secret")
    assert client_id(sdk, "one-secret") == first  # another worker / a restart: same visitor id
    assert client_id(sdk, "another-secret") != first


def test_warns_once_when_no_salt_is_set(sdk, monkeypatch, caplog):  # noqa: F811
    monkeypatch.setattr(sdk_fastapi, "_salt_warned", False)
    _runtime.get().settings.guard_salt = ""
    with caplog.at_level(logging.WARNING, logger="llmops_toolkit"):
        sdk_fastapi._warn_without_salt()
        sdk_fastapi._warn_without_salt()
    hits = [r for r in caplog.records if "LLMOPS_GUARD_SALT" in r.getMessage()]
    assert len(hits) == 1


def test_no_warning_with_a_salt_or_with_ids_off(sdk, monkeypatch, caplog):  # noqa: F811
    monkeypatch.setattr(sdk_fastapi, "_salt_warned", False)
    with caplog.at_level(logging.WARNING, logger="llmops_toolkit"):
        _runtime.get().settings.guard_salt = "s"
        sdk_fastapi._warn_without_salt()
        _runtime.get().settings.guard_salt = ""
        _runtime.get().settings.guard_client_id = False
        sdk_fastapi._warn_without_salt()
    assert not [r for r in caplog.records if "LLMOPS_GUARD_SALT" in r.getMessage()]
