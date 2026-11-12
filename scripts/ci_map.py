"""App map stack checks (docs/APP_MAP.md, sub-steps A1 and later).

A1: the real demo app (run from the repository root, as a process) sends spans, and the spans in
PostgreSQL say where each step lives: a path relative to the project, never an absolute one.
"""

from __future__ import annotations

from ci_lib import check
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
