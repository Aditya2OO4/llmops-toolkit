"""review-1 F-021: a second init() does not block its caller; bad span attrs do not raise."""

from __future__ import annotations

import threading
import time

import pytest

from llmops_toolkit import _runtime, codeloc
from llmops_toolkit.spans import span
from tests.test_sdk_core import FakeClient, start


@pytest.fixture(autouse=True)
def _clean_runtime():
    yield
    _runtime.shutdown(0.5)


def test_second_init_returns_at_once_while_the_old_sender_is_stuck():
    release = threading.Event()
    stuck = FakeClient(block=release)  # the server never answers
    start(stuck)
    _runtime.emit({"type": "log", "ts": time.time(), "level": "INFO", "msg": "x", "logger": "t"})
    _runtime.get().transport.wake()
    time.sleep(0.2)  # the sender is now inside post()
    t0 = time.monotonic()
    start(FakeClient())  # re-init
    assert time.monotonic() - t0 < 1.0  # used to wait up to 5 s for the old sender thread
    release.set()


def test_events_buffered_before_a_reinit_are_still_sent_by_the_old_sender():
    old = FakeClient()
    start(old)
    _runtime.emit({"type": "log", "ts": time.time(), "level": "INFO", "msg": "kept", "logger": "t"})
    start(FakeClient())
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline and not old.events:
        time.sleep(0.02)
    assert [e["msg"] for e in old.events] == ["kept"]


@pytest.mark.parametrize("attrs", [5, "text", ["a", "b"], object()])
def test_span_with_attrs_that_are_not_a_dict_does_not_raise(attrs):
    with span("work", attrs=attrs) as s:  # type: ignore[arg-type]
        assert set(s.attrs) <= set(codeloc.RESERVED)  # at most the location, none of the bad value
