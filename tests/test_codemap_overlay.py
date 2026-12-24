"""Joining what ran onto the code map (docs/APP_MAP.md Part 2, "Joining what ran"): one part to
one step or no match; "never seen running" only where the running app could have shown it."""

from __future__ import annotations

from pathlib import Path

from llmops_server.appmap.runtime import RuntimeStep
from llmops_server.codemap import scan
from llmops_server.codemap.overlay import join, same_function

FIX = Path(__file__).resolve().parent / "fixtures" / "codemap"


def step(kind, key, function=None, calls=10, errors=1, sid=None):
    return RuntimeStep(
        step_id=sid or f"st_{abs(hash((kind, key))) % 16**12:012x}", kind=kind, key=key, title=key,
        function=function, calls=calls, errors=errors, typical_ms=12.0, slow_ms=80.0,
        cost_usd=0.5 if kind == "llm" else 0.0, input_tokens=100 if kind == "llm" else 0,
        output_tokens=20 if kind == "llm" else 0,
    )  # fmt: skip


def runtime_of(graph, label):
    return next(n.runtime for n in graph.nodes if n.label == label)


def test_same_function_matches_whole_dotted_parts_only():
    assert same_function("app.main.search", "main.search")
    assert same_function("main.search", "app.main.search")  # started from another folder
    assert same_function("a.b", "a.b")
    assert not same_function("app.main.search", "in.search")  # "main" != "in"
    assert not same_function("app.research", "search")
    assert not same_function(None, "x") and not same_function("x", None)


def test_a_part_with_numbers_a_part_never_seen_and_an_unmapped_step():
    g = scan(FIX / "llm_helper")
    joined, unmapped = join(
        g,
        [
            step("http_server", "POST /ask", "llm_helper.app.ask"),
            step("llm", "llm_helper.helpers.answer", "llm_helper.helpers.answer"),
            step("task", "reports.weekly", "jobs.weekly"),  # no task in this code
        ],
    )
    ask = runtime_of(joined, "POST /ask")
    assert ask.status == "seen" and ask.calls == 10 and ask.failed == 1 and ask.failed_ratio == 0.1
    assert ask.typical_ms == 12.0 and ask.slow_ms == 80.0
    answer = runtime_of(joined, "openai call in answer")
    assert answer.status == "seen" and answer.cost_usd == 0.5 and answer.input_tokens == 100
    # outside lo.track_llm the toolkit cannot see it: "not tracked", never "never seen running"
    claude = runtime_of(joined, "anthropic call in summarise")
    assert claude.status == "not_tracked" and claude.reason == "not_wrapped"
    for label in ("answer", "Redis", "HTTP calls (httpx)"):
        assert runtime_of(joined, label).status == "not_joinable"
        assert runtime_of(joined, label).reason == "no_identity"
    assert [(u.kind, u.title, u.reason) for u in unmapped] == [
        ("task", "reports.weekly", "not_found")
    ]
    assert all(n.runtime is None for n in g.nodes)  # the cached scan is never changed


def test_routes_never_seen_and_tasks_by_name():
    g = scan(FIX / "celery_enqueue")
    joined, unmapped = join(g, [step("task", "emails.send"), step("http_server", "GET /other")])
    assert runtime_of(joined, "emails.send").status == "seen"
    assert runtime_of(joined, "tasks.cleanup").status == "never_seen"
    assert runtime_of(joined, "POST /signup").status == "never_seen"
    assert [u.title for u in unmapped] == ["GET /other"]


def test_kind_missing_is_no_data_not_never_seen():
    """The app sends AI calls but no endpoints at all: FastAPI may not be instrumented, so the
    routes cannot be called "never seen running"."""
    g = scan(FIX / "celery_enqueue")
    joined, _ = join(g, [step("llm", "x.y", "x.y")])
    signup = runtime_of(joined, "POST /signup")
    assert signup.status == "no_data" and signup.reason == "kind_missing"


def test_nothing_from_the_app_at_all():
    joined, unmapped = join(scan(FIX / "llm_helper"), [])
    assert {n.runtime.status for n in joined.nodes} == {"no_data"}
    assert {n.runtime.reason for n in joined.nodes} == {"no_app_data"}
    assert unmapped == []


def test_an_ambiguous_match_is_no_match():
    g = scan(FIX / "nested_routers")
    # one handler serves PUT and PATCH: a step found only by function would match... the
    # route keys are exact, so each method matches its own step
    joined, unmapped = join(
        g,
        [
            step("http_server", "PUT /api/v1/shop/items/{item_id}", sid="st_000000000001"),
            step("http_server", "PATCH /api/v1/shop/items/{item_id}", sid="st_000000000002"),
        ],
    )
    assert runtime_of(joined, "PUT /api/v1/shop/items/{item_id}").status == "seen"
    assert runtime_of(joined, "PATCH /api/v1/shop/items/{item_id}").status == "seen"
    assert unmapped == []
    # two steps carry the same handler function and method, and the route key matches neither
    joined, unmapped = join(
        g,
        [
            step("http_server", "GET /a", "shop.routers.items.get_item", sid="st_00000000000a"),
            step("http_server", "GET /b", "shop.routers.items.get_item", sid="st_00000000000b"),
        ],
    )
    got = runtime_of(joined, "GET /api/v1/shop/items/{item_id}")
    assert got.status == "not_joinable" and got.reason == "ambiguous" and got.calls == 0
    assert {u.title for u in unmapped} == {"GET /a", "GET /b"}


def test_one_step_claimed_by_two_parts_is_unmapped_as_ambiguous(tmp_path):
    (tmp_path / "a.py").write_text(
        "from fastapi import FastAPI\napp = FastAPI()\n"
        "@app.get('/same')\ndef one():\n    pass\n@app.get('/same')\ndef two():\n    pass\n"
    )
    joined, unmapped = join(scan(tmp_path), [step("http_server", "GET /same")])
    assert {n.runtime.reason for n in joined.nodes} == {"ambiguous"}
    assert [(u.title, u.reason) for u in unmapped] == [("GET /same", "ambiguous")]


def test_an_incomplete_route_path_falls_back_to_the_handler_function():
    g = scan(FIX / "nested_routers")
    joined, unmapped = join(
        g, [step("http_server", "POST /api/v1/orders/", "routers.orders.create_order")]
    )
    assert runtime_of(joined, "POST /api/v1/").status == "seen"
    assert unmapped == []
