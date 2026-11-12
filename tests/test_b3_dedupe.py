"""review-1 F-011: a batch the SDK resends is stored and counted once."""

from __future__ import annotations

import copy

from llmops_server import batch_ids
from llmops_server.models import LlmCall, Task
from llmops_server.models_ui import logs, minute_rollups
from llmops_toolkit.buffer import EventBuffer
from llmops_toolkit.transport import Transport
from tests.conftest import AUTH, make_events
from tests.test_ui_rollups import count, rollup_sum


def post(client, events, batch_id=None):
    headers = AUTH | ({"X-LLMOps-Batch": batch_id} if batch_id else {})
    r = client.post("/v1/ingest", json=events, headers=headers)
    assert r.status_code == 202
    assert client.app.state.writer.flush()
    return r.json()


def test_resent_llm_event_is_stored_and_counted_once_even_without_a_batch_id(client):
    events = [e for e in make_events("shop") if e["type"] == "llm"]
    post(client, events)
    post(client, copy.deepcopy(events))
    engine = client.app.state.engine
    assert count(engine, LlmCall) == 1
    assert rollup_sum(engine, minute_rollups, "llm_calls") == 1
    assert rollup_sum(engine, minute_rollups, "input_tokens") == events[0]["input_tokens"]


def test_resent_batch_with_the_same_id_does_not_double_tasks_and_logs(client):
    events = [e for e in make_events("shop") if e["type"] in ("task", "log", "llm")]
    first = post(client, events, "batch-aaaaaaaa")
    again = post(client, copy.deepcopy(events), "batch-aaaaaaaa")
    engine = client.app.state.engine
    assert again == first  # the first answer, replayed
    assert count(engine, Task) == 1 and count(engine, logs) == 1
    assert rollup_sum(engine, minute_rollups, "tasks_ok") == 1


def test_a_different_batch_id_is_stored(client):
    events = [e for e in make_events("shop") if e["type"] == "task"]
    post(client, events, "batch-aaaaaaaa")
    post(client, copy.deepcopy(events), "batch-bbbbbbbb")
    assert count(client.app.state.engine, Task) == 2


def test_a_refused_batch_is_not_remembered(client, monkeypatch):
    """429 means nothing was stored: the SDK resend with the same id must go through."""
    events = [e for e in make_events("shop") if e["type"] == "task"]
    writer = client.app.state.writer
    monkeypatch.setattr(type(writer), "overloaded", property(lambda self: True))
    r = client.post("/v1/ingest", json=events, headers=AUTH | {"X-LLMOps-Batch": "batch-cccccccc"})
    assert r.status_code == 429
    monkeypatch.undo()
    post(client, events, "batch-cccccccc")
    assert count(client.app.state.engine, Task) == 1


def test_malformed_batch_id_is_ignored_not_rejected(client):
    events = [e for e in make_events("shop") if e["type"] == "task"]
    post(client, events, "bad id!")
    post(client, copy.deepcopy(events), "bad id!")
    assert count(client.app.state.engine, Task) == 2  # no id, no dedupe (and no error)


def test_recent_batches_expire_and_stay_bounded():
    r = batch_ids.RecentBatches(ttl_s=10, max_ids=3)
    r.remember("sdk", "a" * 8, {"x": 1}, now=0)
    assert r.get("sdk", "a" * 8, now=5) == {"x": 1}
    assert r.get("sdk", "a" * 8, now=11) is None
    for i in range(5):
        r.remember("sdk", f"id-{i:06d}", {}, now=20)
    assert len(r._seen) == 3


class FlakyClient:
    """Times out once, then accepts; records the batch header of every attempt."""

    def __init__(self) -> None:
        self.headers: list[dict] = []

    def post(self, url, content=None, headers=None):
        self.headers.append(dict(headers))
        if len(self.headers) == 1:
            raise TimeoutError("slow server")

        class R:
            status_code = 202

        return R()


def test_sdk_resends_a_batch_with_the_same_id_and_a_new_batch_gets_a_new_id():
    client = FlakyClient()
    t = Transport("http://x", "k", EventBuffer(100), client=client, backoff=0)
    t._send([{"type": "task"}])
    t._send([{"type": "task"}])
    first, retry, second = (h["X-LLMOps-Batch"] for h in client.headers)
    assert first == retry and second != first
    assert batch_ids.clean(first) == first


def test_migration_0007_removes_existing_duplicates_and_keeps_the_oldest(tmp_path):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text

    import llmops_server

    url = f"sqlite:///{tmp_path / 'old.db'}"
    cfg = Config()
    cfg.set_main_option("script_location", str(llmops_server.__path__[0] + "/migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "0006")
    cols = (
        "trace_id, span_id, service, env, provider, model, input_tokens, output_tokens,"
        " cost_usd, latency_ms, streaming, ts"
    )
    row = "'{t}', '{s}', 'shop', 'test', 'p', 'm', {n}, 0, 0, 1, 0, '2025-10-09 08:00:00'"
    engine = create_engine(url)
    with engine.begin() as conn:
        for n, (t, s) in enumerate(
            [("a" * 32, "b" * 16), ("a" * 32, "b" * 16), ("c" * 32, "d" * 16)]
        ):
            conn.execute(
                text(f"INSERT INTO llm_calls ({cols}) VALUES ({row.format(t=t, s=s, n=n)})")
            )
    command.upgrade(cfg, "head")
    with engine.connect() as conn:
        tokens = sorted(conn.execute(text("SELECT input_tokens FROM llm_calls")).scalars())
    assert tokens == [0, 2]  # the older of the two duplicates (0) and the unique row (2)
