"""App map A2: steps, rollups and arrows are counted exactly once at ingest and by the rebuild."""

from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from llmops_server import retention
from llmops_server.appmap import rebuild
from llmops_server.models import Span
from llmops_server.models_map import step_edges, step_rollups, steps
from tests.conftest import AUTH
from tests.test_ui_rollups import T0, post


def sp(
    n, name, kind="internal", parent=None, trace=1, status="ok", dur=10.0, service="shop", **attrs
):
    return {
        "type": "span", "service": service, "env": "test", "trace_id": f"{trace:032x}",
        "span_id": f"{n:016x}", "parent_id": f"{parent:016x}" if parent else None, "name": name,
        "kind": kind, "start_ts": T0 + n, "duration_ms": dur, "status": status, "attrs": attrs,
    }  # fmt: skip


def http(n, route="/a", **kw):
    attrs = {"http.route": route, "http.method": "GET", "http.status": 200}
    return sp(n, f"GET {route}", "http_server", **{**kw, **attrs})


def llm_event(n, cost=0.01, tokens=(100, 20), trace=1):
    return {
        "type": "llm", "service": "shop", "env": "test", "ts": T0 + n, "trace_id": f"{trace:032x}",
        "span_id": f"{n:016x}", "provider": "groq", "model": "llama", "input_tokens": tokens[0],
        "output_tokens": tokens[1], "cost_usd": cost, "latency_ms": 100.0, "streaming": False,
    }  # fmt: skip


def table(engine, t):
    with engine.connect() as conn:
        return [dict(r) for r in conn.execute(select(t)).mappings()]


def graph(engine) -> dict[tuple[str, str], int]:
    """{(parent key, child key): calls}, summed over buckets."""
    keys = {r["step_id"]: r["key"] for r in table(engine, steps)}
    out: dict[tuple[str, str], int] = {}
    for e in table(engine, step_edges):
        pair = (
            keys.get(e["parent_step"], e["parent_step"]),
            keys.get(e["child_step"], e["child_step"]),
        )
        out[pair] = out.get(pair, 0) + e["calls"]
    return out


def calls(engine) -> dict[str, int]:
    keys = {r["step_id"]: r["key"] for r in table(engine, steps)}
    out: dict[str, int] = {}
    for r in table(engine, step_rollups):
        out[keys[r["step_id"]]] = out.get(keys[r["step_id"]], 0) + r["calls"]
    return out


# -- steps and rollups ---------------------------------------------------------------------------


def test_calls_errors_duration_and_histogram_are_counted_per_step(client):
    post(
        client,
        [
            sp(1, "work", dur=40.0),
            sp(2, "work", status="error", dur=600.0, **{"error.type": "Boom"}),
        ],
    )
    (r,) = table(client.app.state.engine, step_rollups)
    assert (r["calls"], r["errors"], r["duration_ms_sum"]) == (2, 1, 640.0)
    assert r["h03"] == 1 and r["h07"] == 1  # 40 ms (<= 50) and 600 ms (<= 1000)
    (s,) = table(client.app.state.engine, steps)
    assert (s["kind"], s["key"], s["title"]) == ("internal", "work", "work")
    assert s["last_error_type"] == "Boom" and s["last_error_trace_id"] == f"{1:032x}"


def test_step_row_keeps_the_location_label_and_first_and_last_seen(client):
    where = {"code.function": "app.pipeline.run", "code.file": "app/pipeline.py", "code.line": 12}
    post(client, [sp(1, "retrieve", **where, **{"step.label": "Find documents"})])
    post(client, [sp(900, "retrieve")])  # a later span from an old SDK adds no location
    (s,) = table(client.app.state.engine, steps)
    assert (s["function"], s["file"], s["line"], s["label"]) == (
        "app.pipeline.run", "app/pipeline.py", 12, "Find documents",
    )  # fmt: skip
    first, last = (datetime.fromtimestamp(T0 + n, timezone.utc) for n in (1, 900))
    assert s["first_seen"].replace(tzinfo=timezone.utc) == first
    assert s["last_seen"].replace(tzinfo=timezone.utc) == last


def test_a_retried_span_is_counted_once_in_the_same_batch_and_in_a_later_one(client):
    batch = [sp(1, "work"), sp(1, "work")]  # the same span twice in one batch
    post(client, batch)
    post(client, copy.deepcopy(batch))  # and the whole batch again later
    assert calls(client.app.state.engine) == {"work": 1}


def test_eval_spans_and_publish_spans_add_no_calls(client):
    post(client, [
        sp(1, "case 1", **{"eval.run_id": "r1"}),
        sp(2, "publish send", "task"),
        sp(3, "task send", "task", **{"celery.task": "send"}),
    ])  # fmt: skip
    assert calls(client.app.state.engine) == {"send": 1}


def test_ai_cost_and_tokens_land_on_the_step_of_the_same_span(client):
    where = {"code.function": "app.score", "llm.model": "llama"}
    post(client, [sp(1, "llm groq/llama", "llm", **where), llm_event(1, cost=0.02, tokens=(10, 5))])
    post(client, [sp(2, "llm groq/llama", "llm", **where)])
    post(
        client, [llm_event(2, cost=0.03, tokens=(7, 3))]
    )  # the event in a later batch than its span
    (r,) = table(client.app.state.engine, step_rollups)
    assert r["calls"] == 2 and round(r["cost_usd"], 6) == 0.05
    assert (r["input_tokens"], r["output_tokens"]) == (17, 8)


def test_an_ai_event_whose_span_never_arrived_adds_nothing(client):
    post(client, [llm_event(5)])
    assert table(client.app.state.engine, step_rollups) == []


def test_step_counts_equal_the_raw_spans(client):
    events = [http(i, "/a") for i in range(1, 8)] + [
        sp(10 + i, "db", "db", parent=i + 1) for i in range(5)
    ]
    post(client, events)
    engine = client.app.state.engine
    with engine.connect() as conn:
        raw = conn.execute(select(func.count()).select_from(Span.__table__)).scalar_one()
    assert sum(calls(engine).values()) == raw == 12


# -- arrows: each pair counted exactly once, whichever span arrives first -------------------------


def test_parent_first(client):
    post(client, [http(1)])
    post(client, [sp(2, "db", "db", parent=1)])
    assert graph(client.app.state.engine) == {("GET /a", "db"): 1}


def test_child_first(client):
    post(client, [sp(2, "db", "db", parent=1)])
    assert graph(client.app.state.engine) == {}  # the parent has not arrived: no arrow yet
    post(client, [http(1)])
    assert graph(client.app.state.engine) == {("GET /a", "db"): 1}


def test_same_batch_in_either_order(client):
    post(client, [sp(2, "db", "db", parent=1), http(1)])
    post(client, [http(3, trace=2), sp(4, "db", "db", parent=3, trace=2)])
    assert graph(client.app.state.engine) == {("GET /a", "db"): 2}


def test_retries_never_count_an_arrow_twice(client):
    parent, child = [http(1)], [sp(2, "db", "db", parent=1)]
    post(client, parent)
    post(client, child)
    post(client, copy.deepcopy(child))
    post(client, copy.deepcopy(parent))
    post(client, copy.deepcopy(parent) + copy.deepcopy(child))
    assert graph(client.app.state.engine) == {("GET /a", "db"): 1}
    assert calls(client.app.state.engine) == {"GET /a": 1, "db": 1}


def test_many_children_and_a_chain(client):
    post(client, [
        sp(4, "leaf", parent=3), sp(3, "mid", parent=1), http(1),
        sp(5, "db", "db", parent=1), sp(6, "db", "db", parent=1),
    ])  # fmt: skip
    assert graph(client.app.state.engine) == {
        ("GET /a", "mid"): 1,
        ("mid", "leaf"): 1,
        ("GET /a", "db"): 2,
    }


def test_no_arrow_from_a_step_to_itself(client):
    post(client, [sp(2, "same", parent=1), sp(1, "same")])  # recursion: a step calling itself
    assert graph(client.app.state.engine) == {}


def test_publish_gives_one_arrow_from_the_caller_to_the_task_and_none_from_the_task_to_itself(
    client,
):
    post(client, [
        http(1), sp(2, "publish send", "task", parent=1),
        sp(3, "task send", "task", parent=2, **{"celery.task": "send"}),
    ])  # fmt: skip
    assert graph(client.app.state.engine) == {("GET /a", "send"): 1}
    assert calls(client.app.state.engine) == {"GET /a": 1, "send": 1}


def test_arrows_between_apps_are_not_drawn(client):
    post(client, [http(1, service="api"), sp(2, "work", parent=1, service="worker")])
    assert graph(client.app.state.engine) == {}


def test_arrow_timing_is_the_childs_and_errors_are_counted(client):
    post(client, [http(1), sp(2, "db", "db", parent=1, dur=30.0, status="error")])
    (e,) = table(client.app.state.engine, step_edges)
    assert (e["calls"], e["errors"], e["duration_ms_sum"]) == (1, 1, 30.0)


# -- rebuild (backfill) and retention -------------------------------------------------------------


def snapshot(engine):
    rolls = [(r["step_id"], r["calls"], r["errors"], round(r["cost_usd"], 6), r["input_tokens"])
             for r in table(engine, step_rollups)]  # fmt: skip
    return sorted(rolls), graph(engine)


def seed_realistic(client):
    where = {"code.function": "app.score", "llm.model": "llama"}
    post(
        client,
        [http(1), sp(2, "db", "db", parent=1), sp(3, "llm groq/llama", "llm", parent=1, **where)],
    )
    post(
        client, [llm_event(3, cost=0.04), http(10, trace=2), sp(11, "db", "db", parent=10, trace=2)]
    )
    post(client, [sp(20, "orphan", parent=999, trace=3)])


def test_rebuild_after_truncating_gives_the_same_totals(client):
    seed_realistic(client)
    engine = client.app.state.engine
    before = snapshot(engine)
    assert before[1] and before[0]
    with engine.begin() as conn:
        for t in (step_rollups, step_edges, steps):
            conn.execute(t.delete())
    assert rebuild.rebuild_if_empty(engine)  # steps empty and spans stored: the startup path
    assert snapshot(engine) == before
    with engine.begin() as conn:  # and again without a truncate: idempotent
        rebuild.rebuild(conn)
    assert snapshot(engine) == before


def test_rebuild_since_keeps_older_buckets(client):
    seed_realistic(client)
    engine = client.app.state.engine
    before = snapshot(engine)
    old = datetime.fromtimestamp(T0 - 30 * 86_400, timezone.utc)
    with engine.begin() as conn:  # a month-old bucket whose raw spans are long gone
        row = {"service": "shop", "env": "test", "bucket_ts": old, "step_id": "st_000000000000"}
        conn.execute(
            step_rollups.insert(),
            {**row, **{c.name: 0 for c in step_rollups.c if c.name not in row}, "calls": 9},
        )
        since = datetime.fromtimestamp(T0 - 3600, timezone.utc)
        rebuild.rebuild(conn, since)
    with engine.connect() as conn:
        kept = conn.execute(
            select(step_rollups.c.calls).where(step_rollups.c.bucket_ts == old)
        ).scalar_one()
    assert kept == 9
    assert snapshot(engine)[1] == before[1]


def test_retention_removes_old_map_rows(client):
    seed_realistic(client)
    engine = client.app.state.engine
    now = datetime.fromtimestamp(T0, timezone.utc)
    assert retention.purge_ui(engine, 7, 90, now=now)["step_rollups"] == 0
    later = now + timedelta(days=16)
    counts = retention.purge_ui(engine, 7, 90, now=later, map_days=15)
    assert counts["step_rollups"] >= 1 and counts["step_edges"] >= 1 and counts["steps"] >= 1
    assert table(engine, step_rollups) == [] and table(engine, steps) == []


def test_a_map_failure_never_costs_the_batch_its_real_data(client, monkeypatch):
    from llmops_server.appmap import rollup

    def boom(self, conn):
        raise RuntimeError("map exploded")

    monkeypatch.setattr(rollup.MapAccumulator, "upsert", boom)
    r = client.post("/v1/ingest", json=[http(1), sp(2, "db", "db", parent=1)], headers=AUTH)
    assert r.status_code == 202 and client.app.state.writer.flush()
    with client.app.state.engine.connect() as conn:
        assert conn.execute(select(func.count()).select_from(Span.__table__)).scalar_one() == 2
