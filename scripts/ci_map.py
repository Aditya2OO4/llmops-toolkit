"""App map stack checks (docs/APP_MAP.md, sub-steps A1 and later).

A1: the real demo app (run from the repository root, as a process) sends spans, and the spans in
PostgreSQL say where each step lives: a path relative to the project, never an absolute one.
A2: the step rollups and arrows equal the raw tables; after truncating them the backfill restores
the same totals; the ingest rate is printed.
A3: the real /map answer names the demo app's steps and arrows with numbers equal to the database;
its p95 is printed on a seeded database (100 steps, a week of buckets) and gated at 500 ms.
"""

from __future__ import annotations

import subprocess
import time

import httpx
from ci_lib import API_KEY, COMPOSE, SERVER, check
from ci_phase2 import psql_count
from ci_ui3 import DemoApp, _once

APP, ENV = "demo", "ci-map"  # its own environment: other checks' traffic does not mix in
WHERE = f"service = '{APP}' AND env = '{ENV}'"


def _traffic() -> str | None:
    with DemoApp(env=ENV) as app:
        for i in range(1, 4):
            app.get(f"/items/{i}").raise_for_status()  # an endpoint with a `lo.span` inside
        app.get("/llm").raise_for_status()  # an endpoint that asks a tracked AI function
    return None


def _count_at_least(sql_where: str, minimum: int = 1):
    def run() -> str | None:
        n = psql_count(f"SELECT count(*) FROM spans WHERE {WHERE} AND {sql_where}")
        return None if n >= minimum else f"{n} matching spans, want at least {minimum}"

    return run


def _count_is_zero(sql_where: str):
    def run() -> str | None:
        n = psql_count(f"SELECT count(*) FROM spans WHERE {WHERE} AND {sql_where}")
        return None if n == 0 else f"{n} spans match, want none"

    return run


def run() -> None:
    check("map A1: demo traffic with code locations sent", _once(_traffic))
    code_file = "attrs->>'code.file'"
    check(
        "map A1: endpoint spans carry code.file under examples/demo_app/",
        _count_at_least(f"kind = 'http_server' AND {code_file} LIKE 'examples/demo_app/%'", 4),
    )
    check(
        "map A1: the lo.span step carries its function and line",
        _count_at_least(
            "name = 'load_item' AND attrs->>'code.function' LIKE 'examples.demo_app.app.%' "
            "AND (attrs->>'code.line')::int > 0",
            3,
        ),
    )
    check(
        "map A1: the tracked AI call carries the function it wraps",
        _count_at_least("kind = 'llm' AND attrs->>'code.function' = 'examples.demo_app.app.chat'"),
    )
    check(
        "map A1: no code.file is an absolute path",
        _count_is_zero(f"{code_file} ~ '^(/|[A-Za-z]:|.*[\\\\])'"),
    )
    run_a2()


# -- A2 ----------------------------------------------------------------------------------------
MAP_WHERE = f"service = '{APP}' AND env = '{ENV}'"


def _sql(sql: str) -> None:
    subprocess.run(
        [*COMPOSE, "exec", "-T", "postgres", "psql", "-U", "llmops", "-d", "llmops", "-c", sql],
        capture_output=True, text=True, check=True,
    )  # fmt: skip


def _totals() -> tuple[int, int, int, float]:
    """(step calls, arrow calls, steps, cost) of the demo traffic in the map tables."""
    calls = psql_count(f"SELECT coalesce(sum(calls), 0) FROM step_rollups WHERE {MAP_WHERE}")
    arrows = psql_count(f"SELECT coalesce(sum(calls), 0) FROM step_edges WHERE {MAP_WHERE}")
    n = psql_count(f"SELECT count(*) FROM steps WHERE {MAP_WHERE}")
    cost = psql_count(
        f"SELECT round(coalesce(sum(cost_usd), 0) * 1000000) FROM step_rollups WHERE {MAP_WHERE}"
    )
    return calls, arrows, n, cost / 1e6


def _calls_equal_raw_spans() -> str | None:
    calls = psql_count(f"SELECT coalesce(sum(calls), 0) FROM step_rollups WHERE {MAP_WHERE}")
    raw = psql_count(
        f"SELECT count(*) FROM spans WHERE {MAP_WHERE} "
        "AND NOT (kind = 'task' AND name LIKE 'publish %') AND NOT (attrs ? 'eval.run_id')"
    )
    return None if calls == raw and raw > 0 else f"step calls {calls}, raw spans {raw}"


def _cost_equals_raw() -> str | None:
    mapped = _totals()[3]
    raw = (
        psql_count(
            f"SELECT round(coalesce(sum(cost_usd), 0) * 1000000) FROM llm_calls WHERE {MAP_WHERE}"
        )
        / 1e6
    )
    return (
        None
        if abs(mapped - raw) <= max(raw * 0.001, 1e-6)
        else f"map cost {mapped}, llm_calls {raw}"
    )


def _arrow_endpoint_to_span() -> str | None:
    n = psql_count(
        "SELECT coalesce(sum(e.calls), 0) FROM step_edges e "
        "JOIN steps p ON p.service = e.service AND p.env = e.env AND p.step_id = e.parent_step "
        "JOIN steps c ON c.service = e.service AND c.env = e.env AND c.step_id = e.child_step "
        f"WHERE e.service = '{APP}' AND e.env = '{ENV}' "
        "AND p.key = 'GET /items/{item_id}' AND c.key = 'load_item'"
    )
    return None if n >= 3 else f"GET /items/{{item_id}} -> load_item counted {n} times, want 3"


def _rebuild_restores_the_totals() -> str | None:
    before = _totals()
    _sql("TRUNCATE steps, step_rollups, step_edges")
    subprocess.run(
        [*COMPOSE, "exec", "-T", "llmops-server", "python", "-m", "llmops_server.backfill"],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    after = _totals()
    ok = before[:3] == after[:3] and abs(before[3] - after[3]) <= max(before[3] * 0.001, 1e-6)
    return None if ok else f"before {before}, after the rebuild {after}"


def _ingest_rate() -> str | None:
    """Report only: events per second through the real ingest path with the map switched on."""
    n, trace = 5_000, "ab" * 16
    base = {"type": "span", "service": "ci-map-rate", "env": "ci", "trace_id": trace}
    base |= {"parent_id": None, "kind": "internal", "duration_ms": 5.0, "status": "ok", "attrs": {}}
    events = [
        base | {"span_id": f"{i:016x}", "name": f"step {i % 20}", "start_ts": time.time()}
        for i in range(n)
    ]
    t0 = time.monotonic()
    for i in range(0, n, 500):
        r = httpx.post(f"{SERVER}/v1/ingest", json=events[i : i + 500],
                       headers={"Authorization": f"Bearer {API_KEY}"}, timeout=30)  # fmt: skip
        r.raise_for_status()
    rate = n / (time.monotonic() - t0)
    print(f"  map A2: ingest rate with the app map on: {rate:,.0f} spans/s (batches of 500)")
    return None


BIG, BIG_STEPS, BIG_BUCKETS = "ci-map-big", 100, 1008  # a week of 10-minute buckets
STEP_COLS = (
    "calls", "errors", *[f"h{i:02d}" for i in range(13)], "input_tokens", "output_tokens",
    "duration_ms_sum", "cost_usd",
)  # fmt: skip


def _map(app: str, env: str, rng: str = "24h") -> dict:
    r = httpx.get(f"{SERVER}/api/v1/apps/{app}/map", params={"env": env, "range": rng}, timeout=30)
    r.raise_for_status()
    return r.json()


def _answer_names_the_demo_steps() -> str | None:
    m = _map(APP, ENV)
    steps = {s["title"]: s for s in m["steps"]}
    ids = {s["id"]: s["title"] for s in m["steps"]}
    arrows = {(ids[e["from"]], ids[e["to"]]): e["calls"] for e in m["edges"]}
    if m["state"] == "empty" or "GET /items/{item_id}" not in steps:
        return f"state {m['state']}, steps {sorted(steps)}"
    if arrows.get(("GET /items/{item_id}", "load_item"), 0) < 3:
        return f"arrow GET /items/{{item_id}} -> load_item missing: {arrows}"
    if "chat" not in steps or steps["chat"]["kind"] != "llm":
        return f"the tracked AI function is not a step: {sorted(steps)}"
    return None


def _answer_equals_the_database() -> str | None:
    m = _map(APP, ENV)
    for s in m["steps"]:
        if s["kind"] != "http_server" or not s["title"].startswith("GET /items"):
            continue
        raw = psql_count(
            f"SELECT count(*) FROM spans WHERE {MAP_WHERE} AND kind = 'http_server' "
            "AND attrs->>'http.route' = '/items/{item_id}'"
        )
        if abs(s["calls"] - raw) > max(1, raw * 0.01):
            return f"{s['title']}: map says {s['calls']}, database has {raw}"
        return None
    return "no GET /items step in the answer"


def _seed_big() -> str | None:
    ts = "date_trunc('hour', now()) - (b * interval '10 minutes')"
    sid = "'st_' || lpad(to_hex(i), 12, '0')"
    values = ["100", "1", *["0"] * 13, "10", "10", "5000", "0.001"]
    _sql(
        "INSERT INTO steps (service, env, step_id, kind, key, title, first_seen, last_seen) "
        f"SELECT '{BIG}', 'ci', {sid}, 'internal', 's' || i, 's' || i, "
        "now() - interval '9 days', now() "
        f"FROM generate_series(1, {BIG_STEPS}) i"
    )
    _sql(
        f"INSERT INTO step_rollups (service, env, bucket_ts, step_id, {', '.join(STEP_COLS)}) "
        f"SELECT '{BIG}', 'ci', {ts}, {sid}, {', '.join(values)} "
        f"FROM generate_series(1, {BIG_STEPS}) i, generate_series(0, {BIG_BUCKETS - 1}) b"
    )
    _sql(
        "INSERT INTO step_edges "
        "(service, env, bucket_ts, parent_step, child_step, calls, errors, duration_ms_sum) "
        f"SELECT '{BIG}', 'ci', {ts}, {sid}, 'st_' || lpad(to_hex(i + 1), 12, '0'), 100, 0, 1000 "
        f"FROM generate_series(1, {BIG_STEPS - 1}) i, generate_series(0, {BIG_BUCKETS - 1}) b"
    )
    # A real database of this size has been through autovacuum: planner statistics, hint bits and
    # the visibility map exist. A bulk load measured right away pays for all of that on its reads.
    _sql("VACUUM (ANALYZE) steps, step_rollups, step_edges")
    return None


def _big_map_is_fast() -> str | None:
    for _ in range(3):
        _map(BIG, "ci", "7d")  # warm-up: first connection, plan and caches are not what is gated
    times = []
    for _ in range(20):
        t0 = time.monotonic()
        m = _map(BIG, "ci", "7d")
        times.append((time.monotonic() - t0) * 1000)
    times.sort()
    p95 = times[int(len(times) * 0.95) - 1]
    median = times[len(times) // 2]
    print(
        f"  map A3: /map p95 {p95:.0f} ms, min {times[0]:.0f}, median {median:.0f}, "
        f"max {times[-1]:.0f} ({BIG_STEPS} steps x {BIG_BUCKETS} buckets; gate 500)"
    )
    if len(m["steps"]) + m["hidden"]["steps"] != BIG_STEPS:
        return f"the answer lost steps: {len(m['steps'])} shown, {m['hidden']['steps']} hidden"
    return None if p95 < 500 else f"p95 {p95:.0f} ms is over the 500 ms gate"


def run_a3() -> None:
    check(
        "map A3: /map names the demo steps and the endpoint -> load_item arrow",
        _answer_names_the_demo_steps,
    )
    check("map A3: the numbers in /map equal the database", _answer_equals_the_database)
    check("map A3: a seeded database (100 steps, a week) is loaded", _once(_seed_big))
    check("map A3: /map p95 is under the 500 ms gate", _once(_big_map_is_fast))


def run_a2() -> None:
    check("map A2: step calls equal the raw spans", _calls_equal_raw_spans)
    check("map A2: AI cost equals the raw LLM calls within 0.1%", _cost_equals_raw)
    check(
        "map A2: the demo endpoint -> load_item arrow is counted once per request",
        _arrow_endpoint_to_span,
    )
    run_a3()
    check(
        "map A2: truncating the map and running the backfill restores the totals",
        _once(_rebuild_restores_the_totals),
    )
    check("map A2: ingest rate printed", _once(_ingest_rate))
