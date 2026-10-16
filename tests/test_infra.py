from __future__ import annotations

import time

import httpx
import pytest
from celery import Celery
from sqlalchemy import create_engine, text

import llmops_toolkit as lo
from llmops_server.schemas import parse_event
from llmops_toolkit import _runtime, context
from llmops_toolkit.config import Settings
from llmops_toolkit.instrumentation import celery as lo_celery
from llmops_toolkit.instrumentation import httpx as lo_httpx
from llmops_toolkit.instrumentation import sqlalchemy as lo_sqla
from llmops_toolkit.instrumentation.redis_queue import QueuePoller
from tests.test_sdk_core import FakeClient, start, wait_for

HEADER = context.HEADER


@pytest.fixture
def sdk():
    client = FakeClient()
    start(client)
    lo_httpx.instrument()
    lo_sqla.instrument()
    return client


def events_of(client, kind=None) -> list[dict]:
    _runtime.shutdown(2.0)
    evs = client.events
    for e in evs:
        parse_event(e)  # all SDK output must satisfy the server contract
    return [e for e in evs if kind is None or e["type"] == kind]


def spans_by_name(client) -> dict[str, dict]:
    return {e["name"]: e for e in events_of(client, "span")}


# ---- celery: producer ---------------------------------------------------------
def test_publish_injects_header_and_emits_child_span(sdk):
    headers = {"id": "task-1"}
    with lo.span("http-root") as root:
        lo_celery._before_publish(sender="t.work", headers=headers, routing_key="celery")
        assert headers[HEADER].startswith(root.trace_id + "-")
        lo_celery._after_publish(sender="t.work", headers=headers)
    pub = spans_by_name(sdk)["publish t.work"]
    assert headers[HEADER] == f"{pub['trace_id']}-{pub['span_id']}"
    assert pub["parent_id"] == root.span_id and pub["kind"] == "task"
    assert pub["attrs"]["messaging.queue"] == "celery"


def test_publish_without_trace_starts_a_trace_and_leaves_no_context(sdk):
    headers = {"id": "task-2"}
    lo_celery._before_publish(sender="t.work", headers=headers)
    assert context.parse_header(headers[HEADER]) is not None
    assert context.current() == (None, None)  # failed publish cannot leave a dangling parent


def test_broker_failure_never_reaches_after_publish_and_pending_is_bounded(sdk):
    for i in range(lo_celery._MAX_PENDING + 50):
        lo_celery._before_publish(sender="t", headers={"id": f"x{i}"})
    assert len(lo_celery._publishing) <= lo_celery._MAX_PENDING
    lo_celery._publishing.clear()


# ---- celery: worker (eager mode runs the same prerun/postrun signals) ----------
def make_app(**conf) -> Celery:
    app = Celery("t", broker="memory://", backend="cache+memory://", task_always_eager=True, **conf)
    lo.instrument_celery(app, poll_queues=False)
    return app


def test_task_continues_trace_and_emits_events(sdk):
    app = make_app()
    engine = create_engine("sqlite://")

    @app.task(name="t.ok")
    def ok():
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return 1

    trace, parent = "c" * 32, "d" * 16
    ok.apply(headers={HEADER: f"{trace}-{parent}"})
    spans = spans_by_name(sdk)
    task_span, db_span = spans["task t.ok"], spans["SELECT"]
    assert task_span["trace_id"] == trace and task_span["parent_id"] == parent
    assert task_span["kind"] == "task" and task_span["status"] == "ok"
    assert db_span["kind"] == "db" and db_span["parent_id"] == task_span["span_id"]
    tasks = events_of(sdk, "task")
    assert [t["state"] for t in tasks] == ["started", "success"]
    assert tasks[0]["duration_ms"] is None and tasks[1]["duration_ms"] >= 0
    assert all(t["trace_id"] == trace and t["task"] == "t.ok" for t in tasks)
    assert context.current() == (None, None)  # context restored after the task


def test_failing_task_marks_span_and_event_failure(sdk):
    app = make_app()

    @app.task(name="t.bad")
    def bad():
        raise ValueError("nope")

    bad.apply()
    span = spans_by_name(sdk)["task t.bad"]
    assert span["status"] == "error" and span["attrs"]["error.type"] == "ValueError"
    assert [t["state"] for t in events_of(sdk, "task")] == ["started", "failure"]
    assert context.current() == (None, None)


def test_task_without_header_starts_its_own_trace(sdk):
    app = make_app()

    @app.task(name="t.solo")
    def solo():
        return 1

    solo.apply()
    span = spans_by_name(sdk)["task t.solo"]
    assert span["parent_id"] is None and len(span["trace_id"]) == 32


def test_instrument_celery_is_idempotent_and_never_raises():
    app = make_app()
    lo.instrument_celery(app)
    lo.instrument_celery(object())  # not a Celery app: must be swallowed


def test_http_to_celery_to_db_in_one_trace_through_a_real_worker(sdk):
    from celery.contrib.testing.worker import start_worker

    app = Celery("rt", broker="memory://", backend="cache+memory://")
    lo.instrument_celery(app, poll_queues=False)
    engine = create_engine("sqlite://")

    @app.task(name="rt.work")
    def work():
        with engine.connect() as conn:
            conn.execute(text("SELECT 42"))
        return 42

    with start_worker(app, perform_ping_check=False, pool="solo", loglevel="WARNING"):
        with lo.span("enqueue-root") as root:
            result = work.delay()
        assert result.get(timeout=20) == 42
        assert wait_for(lambda: _runtime.get() is not None)
    spans = {s["name"]: s for s in events_of(sdk, "span")}
    pub, task, db = spans["publish rt.work"], spans["task rt.work"], spans["SELECT"]
    assert {pub["trace_id"], task["trace_id"], db["trace_id"]} == {root.trace_id}
    assert pub["parent_id"] == root.span_id
    assert task["parent_id"] == pub["span_id"]
    assert db["parent_id"] == task["span_id"]


# ---- queue depth poller ---------------------------------------------------------
class FakeRedis:
    def __init__(self, depths, fail_first=False):
        self.depths, self.fail = depths, fail_first
        self.calls = 0

    def llen(self, key):
        self.calls += 1
        if self.fail and self.calls == 1:
            raise ConnectionError("redis down")
        return self.depths[key]


def test_queue_poller_emits_depth_events(sdk):
    redis = FakeRedis({"celery": 7, "high": 0})
    poller = QueuePoller(lambda: redis, ["celery", "high"], interval=0.05)
    poller.start()
    assert wait_for(lambda: redis.calls >= 4)
    poller.stop()
    queues = events_of(sdk, "queue")
    assert {(q["queue"], q["depth"]) for q in queues} == {("celery", 7), ("high", 0)}


def test_queue_poller_survives_redis_errors(sdk):
    redis = FakeRedis({"celery": 3}, fail_first=True)
    poller = QueuePoller(lambda: redis, ["celery"], interval=0.05)
    poller.start()
    assert wait_for(lambda: redis.calls >= 3)
    poller.stop()
    assert events_of(sdk, "queue")[0]["depth"] == 3


def test_poller_only_for_redis_brokers():
    from llmops_toolkit.instrumentation import redis_queue

    assert redis_queue.start_for_app(Celery("m", broker="memory://")) is None


# ---- httpx -----------------------------------------------------------------------
def test_httpx_call_inside_trace_becomes_client_span(sdk):
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200)))
    with lo.span("root") as root:
        client.get("https://api.example.com:8443/v1/x?key=SECRET")
    span = spans_by_name(sdk)["GET api.example.com"]
    assert span["kind"] == "http_client" and span["parent_id"] == root.span_id
    assert span["attrs"]["http.url"] == "https://api.example.com:8443/v1/x"  # no query string
    assert span["attrs"]["http.status"] == 200 and span["status"] == "ok"


def test_httpx_outside_trace_and_sdk_requests_are_not_traced(sdk):
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200)))
    client.get("https://api.example.com/")  # no active trace
    with lo.span("root"):
        client.get("https://ingest.example.com/v1/ingest", headers={"X-LLMOps-SDK": "python/1"})
    assert [e["name"] for e in events_of(sdk, "span")] == ["root"]


def test_httpx_5xx_and_exceptions_mark_error_and_reraise(sdk):
    def handler(request):
        if request.url.path == "/boom":
            raise httpx.ConnectError("refused")
        return httpx.Response(503)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    with lo.span("root"):
        assert client.get("https://svc.test/x").status_code == 503
        with pytest.raises(httpx.ConnectError):
            client.get("https://svc.test/boom")
    spans = [e for e in events_of(sdk, "span") if e["kind"] == "http_client"]
    assert [s["status"] for s in spans] == ["error", "error"]
    assert spans[1]["attrs"]["error.type"] == "ConnectError"


async def test_httpx_async_client(sdk):
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(201)))
    with lo.span("root") as root:
        await client.get("https://async.test/a")
    await client.aclose()
    span = spans_by_name(sdk)["GET async.test"]
    assert span["parent_id"] == root.span_id and span["attrs"]["http.status"] == 201


# ---- SQLAlchemy ---------------------------------------------------------------------
def test_sqlalchemy_statements_become_db_spans(sdk):
    engine = create_engine("sqlite://")
    with lo.span("root") as root:
        with engine.begin() as conn:
            conn.execute(text("CREATE TABLE t (a INTEGER)"))
            conn.execute(text("INSERT INTO t VALUES (1)"))
            conn.execute(text("SELECT * FROM t WHERE a = 1"))
    dbs = [e for e in events_of(sdk, "span") if e["kind"] == "db"]
    assert [d["name"] for d in dbs] == ["CREATE", "INSERT", "SELECT"]
    assert all(d["parent_id"] == root.span_id for d in dbs)
    assert dbs[0]["attrs"] == {"db.system": "sqlite", "db.operation": "CREATE"}  # no SQL text


def test_sqlalchemy_statement_text_only_with_capture_content(sdk, monkeypatch):
    monkeypatch.setattr(lo, "_settings", Settings(capture_content=True))
    engine = create_engine("sqlite://")
    with lo.span("root"):
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    (db,) = [e for e in events_of(sdk, "span") if e["kind"] == "db"]
    assert db["attrs"]["db.statement"] == "SELECT 1"


def test_sqlalchemy_error_marks_span_and_reraises(sdk):
    engine = create_engine("sqlite://")
    with lo.span("root"):
        with pytest.raises(Exception, match="no such table"):
            with engine.connect() as conn:
                conn.execute(text("SELECT * FROM missing"))
    (db,) = [e for e in events_of(sdk, "span") if e["kind"] == "db"]
    assert db["status"] == "error" and db["attrs"]["error.type"] == "OperationalError"


def test_sqlalchemy_outside_trace_emits_nothing(sdk):
    with create_engine("sqlite://").connect() as conn:
        conn.execute(text("SELECT 1"))
    assert events_of(sdk) == []


# ---- fork safety ----------------------------------------------------------------------
def test_after_fork_gives_child_a_fresh_buffer_and_live_sender_thread():
    start(FakeClient())
    parent = _runtime.get()
    _runtime._after_fork_in_child()  # what os.fork() triggers in the child
    child = _runtime.get()
    assert child is not parent and child.buffer is not parent.buffer
    assert child.transport._thread.is_alive()
    with lo.span("in-child"):
        pass
    assert len(child.buffer) == 1 or child.transport.sent == 1
    time.sleep(0)


def test_after_fork_without_runtime_is_a_noop():
    _runtime.shutdown()
    _runtime._after_fork_in_child()
    assert _runtime.get() is None
