from __future__ import annotations

import asyncio
import gzip
import json
import socket
import threading
import time
from types import SimpleNamespace

import pytest

import llmops_toolkit as lo
from llmops_server.schemas import parse_event
from llmops_toolkit import _runtime, context
from llmops_toolkit.buffer import EventBuffer
from llmops_toolkit.config import Settings
from llmops_toolkit.transport import Transport


class FakeClient:
    """Stands in for httpx.Client. `statuses` are returned in order, then 202."""

    def __init__(self, statuses=(), block: threading.Event | None = None, raises=False):
        self.posts: list[SimpleNamespace] = []
        self.statuses = list(statuses)
        self.block = block
        self.raises = raises

    def post(self, url, content, headers):
        if self.block is not None:
            self.block.wait(10)
        if self.raises:
            raise ConnectionError("boom")
        self.posts.append(SimpleNamespace(url=url, headers=headers, body=gzip.decompress(content)))
        return SimpleNamespace(status_code=self.statuses.pop(0) if self.statuses else 202)

    @property
    def events(self) -> list[dict]:
        return [e for p in self.posts for e in json.loads(p.body)]


def start(client, **kw) -> None:
    settings = Settings(service="sdk-test", env="test", url="http://x", api_key="k", **kw)
    _runtime.start(settings, client)


def wait_for(cond, timeout=3.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


# ---- (a) the app survives a dead server ------------------------------------
def test_server_down_never_raises_or_blocks():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()  # nothing listens here now
    _runtime.start(Settings(service="sdk-test", url=f"http://127.0.0.1:{port}", api_key="k"))
    t0 = time.monotonic()
    for i in range(50):
        with lo.span(f"s{i}"):
            pass
    _runtime.shutdown(2.0)
    assert time.monotonic() - t0 < 5


def test_client_that_raises_is_swallowed():
    client = FakeClient(raises=True)
    start(client)
    with lo.span("x"):
        pass
    _runtime.shutdown(1.0)  # must not raise


def test_user_exception_propagates_and_span_marked_error():
    client = FakeClient()
    start(client)
    with pytest.raises(ValueError):
        with lo.span("boom"):
            raise ValueError("bad")
    _runtime.shutdown(2.0)
    (ev,) = client.events
    assert ev["status"] == "error" and ev["attrs"]["error.type"] == "ValueError"


def test_span_without_init_is_harmless():
    _runtime.shutdown()
    with lo.span("outer") as o:
        with lo.span("inner") as i:
            assert i.parent_id == o.span_id


def test_empty_url_disables_sending():
    lo.init(service="sdk-test", url="")
    with lo.span("x"):
        pass
    assert _runtime.get() is None


# ---- (b) bounded queue ------------------------------------------------------
def test_buffer_never_exceeds_cap_and_drops_oldest():
    buf = EventBuffer(100)
    for i in range(1000):
        buf.put({"i": i})
        assert len(buf) <= 100
    assert buf.dropped == 900
    assert [e["i"] for e in buf.drain(1000)][0] == 900


def test_runtime_queue_bounded_while_sender_is_stuck():
    gate = threading.Event()
    start(FakeClient(block=gate), queue_max=50)
    rt = _runtime.get()
    t0 = time.monotonic()
    for i in range(5000):
        with lo.span(f"s{i}"):
            pass
        assert len(rt.buffer) <= 50
    assert time.monotonic() - t0 < 5  # emitting never blocks on the stuck sender
    gate.set()


# ---- (c) context across asyncio ---------------------------------------------
async def test_trace_propagates_across_asyncio_tasks():
    async def child(n: int):
        with lo.span(f"c{n}") as s:
            await asyncio.sleep(0.01)
            with lo.span(f"g{n}") as g:
                await asyncio.sleep(0.01)
            return s, g

    with lo.span("root") as root:
        pairs = await asyncio.gather(*[asyncio.create_task(child(i)) for i in range(5)])
        assert context.current() == (root.trace_id, root.span_id)  # siblings did not leak
    assert context.current() == (None, None)
    for c, g in pairs:
        assert c.trace_id == g.trace_id == root.trace_id
        assert c.parent_id == root.span_id and g.parent_id == c.span_id


def test_header_roundtrip():
    with lo.span("r") as r:
        header = context.format_header()
    assert header == f"{r.trace_id}-{r.span_id}"
    assert context.parse_header(header) == (r.trace_id, r.span_id)
    assert context.parse_header("garbage") is None
    assert context.parse_header(None) is None
    assert context.format_header() is None


# ---- (d) shutdown flushes ---------------------------------------------------
def test_shutdown_flushes_buffered_events_and_events_match_server_contract():
    client = FakeClient()
    start(client)  # flush interval is 1 s; shutdown must not wait for it
    with lo.span("root", attrs={"k": 1, "bad": object(), "nan": float("nan")}):
        with lo.span("child", kind="nonsense"):
            pass
    t0 = time.monotonic()
    _runtime.shutdown(2.0)
    assert time.monotonic() - t0 < 1.0
    assert len(client.events) == 2
    for raw in client.events:
        ev = parse_event(raw)  # the real server schema accepts what the SDK sends
        assert ev.service == "sdk-test" and ev.env == "test"
    root = next(e for e in client.events if e["name"] == "root")
    assert root["attrs"]["k"] == 1 and "nan" not in root["attrs"]
    assert isinstance(root["attrs"]["bad"], str)
    post = client.posts[0]
    assert post.headers["Authorization"] == "Bearer k"
    assert post.headers["Content-Encoding"] == "gzip"
    assert post.url == "http://x/v1/ingest"


# ---- transport behaviour -----------------------------------------------------
def make_transport(client, **kw):
    buf = EventBuffer(1000)
    tr = Transport("http://x", "k", buf, client=client, backoff=0.01, **kw)
    tr.start()
    return buf, tr


def test_retries_on_429_and_5xx_then_succeeds():
    client = FakeClient(statuses=[429, 503])
    buf, tr = make_transport(client, flush_interval=0.05)
    buf.put({"type": "queue"})
    assert wait_for(lambda: tr.sent == 1)
    assert len(client.posts) == 3
    tr.shutdown()


def test_gives_up_after_max_retries_and_drops():
    client = FakeClient(statuses=[500] * 10)
    buf, tr = make_transport(client, flush_interval=0.05, max_retries=2)
    buf.put({"type": "queue"})
    assert wait_for(lambda: tr.failed == 1)
    assert len(client.posts) == 3 and len(buf) == 0
    tr.shutdown()


def test_401_is_not_retried():
    client = FakeClient(statuses=[401])
    buf, tr = make_transport(client, flush_interval=0.05)
    buf.put({"type": "queue"})
    assert wait_for(lambda: tr.failed == 1)
    assert len(client.posts) == 1
    tr.shutdown()


def test_full_batch_wakes_sender_before_flush_interval():
    client = FakeClient()
    buf, tr = make_transport(client, flush_interval=30, batch_size=200)
    for i in range(200):
        buf.put({"i": i})
    tr.wake()
    assert wait_for(lambda: len(client.events) == 200)
    tr.shutdown()


def test_oversized_batch_is_split():
    client = FakeClient()
    buf, tr = make_transport(client, flush_interval=0.05, batch_size=10)
    for _ in range(4):
        buf.put({"blob": "x" * 400_000})
    assert wait_for(lambda: len(client.events) == 4)
    assert all(len(p.body) <= 1_000_000 for p in client.posts)
    tr.shutdown()


# ---- init -------------------------------------------------------------------
def _timed_init() -> float:
    t0 = time.perf_counter()
    lo.init(service="sdk-test", url="http://127.0.0.1:1")
    elapsed = time.perf_counter() - t0
    _runtime.shutdown(0.1)
    return elapsed


def test_init_is_fast_and_never_raises():
    assert min(_timed_init() for _ in range(5)) < 0.05  # FR1: startup cost < 50 ms


def test_exit_flush_survives_a_slow_sender_start():
    """Regression: a short script exited while the sender thread was still slow to start
    (cold httpx import under load) and the 2 s exit budget dropped its events."""
    gate = threading.Event()
    client = FakeClient(block=gate)
    start(client)
    with lo.span("short-script"):
        pass
    threading.Timer(2.5, gate.set).start()  # sender is "busy" for 2.5 s
    _runtime.shutdown()  # default exit budget
    assert [e["name"] for e in client.events] == ["short-script"]
