"""Code map scanner (docs/APP_MAP.md Part 2): what it finds in the fixture projects, its limits,
and `llmops map scan`. The fixtures in tests/fixtures/codemap are read, never imported."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from llmops_cli.main import app as cli_app
from llmops_server.codemap import CodeGraph, Options, scan
from llmops_server.codemap.schema import NODE_TYPES

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures" / "codemap"


def labels(g: CodeGraph, kind: str) -> dict[str, object]:
    return {n.label: n for n in g.nodes if n.type == kind}


def edges(g: CodeGraph) -> set[tuple[str, str, str]]:
    return {(e.from_, e.to, e.type) for e in g.edges}


def test_nested_routers_join_every_prefix_that_can_be_followed():
    g = scan(FIX / "nested_routers")
    routes = labels(g, "route")
    item = routes["GET /api/v1/shop/items/{item_id}"]
    assert item.path_complete is True and item.method == "GET"
    assert item.file == "shop/routers/items.py" and item.line == 7
    assert item.function == "shop.routers.items.get_item"
    assert routes["PUT /api/v1/shop/items/{item_id}"].path_complete is True  # api_route methods=
    assert routes["PATCH /api/v1/shop/items/{item_id}"].path_complete is True
    assert routes["GET /healthz"].path_complete is True
    # include_router(prefix=<a call>) cannot be followed: shown, but marked incomplete
    assert routes["POST /api/v1/"].path_complete is False
    # a router no app includes: its own prefix only, marked incomplete
    assert routes["GET /lonely/x"].path_complete is False
    assert len(routes) == 6


def test_celery_tasks_and_where_they_are_started():
    g = scan(FIX / "celery_enqueue")
    tasks = labels(g, "task")
    assert set(tasks) == {"emails.send", "tasks.cleanup"}  # explicit name=, then Celery's default
    assert tasks["emails.send"].summary == "Send the welcome email."
    assert tasks["emails.send"].summary_source == "docstring"
    signup = "route:api.signup:POST /signup"
    assert (signup, "task:tasks.send_email", "enqueues") in edges(g)
    assert (signup, "task:tasks.cleanup", "enqueues") in edges(g)
    assert g.stats.unresolved_calls == 1  # job.delay() on an unknown object: counted, not guessed


def test_llm_call_inside_a_helper_databases_and_outside_calls():
    g = scan(FIX / "llm_helper")
    llm = labels(g, "llm_call")
    openai, claude = llm["openai call in answer"], llm["anthropic call in summarise"]
    assert openai.provider == "openai" and openai.tracked is True
    assert openai.function == "helpers.answer" and openai.lines == [17]
    assert claude.provider == "anthropic" and claude.tracked is False  # no lo.track_llm on it
    e = edges(g)
    assert ("route:app.ask:POST /ask", "helpers.answer", "calls") in e
    assert ("helpers.answer", "helpers.summarise", "calls") in e
    assert ("helpers.answer", "llm_call:helpers.answer:openai", "uses") in e
    assert ("helpers.answer", "datastore:redis", "uses") in e
    assert ("helpers.fetch_page", "external_http:httpx", "uses") in e
    route = labels(g, "route")["POST /ask"]
    assert route.summary == "Route POST /ask - calls 2 functions"
    assert labels(g, "function")["answer"].summary == (
        "Function answer - calls 1 function, uses openai, redis"
    )


def test_langchain_counts_model_calls_not_prompts_or_parsers(tmp_path):
    (tmp_path / "chain.py").write_text(
        "from langchain_core.output_parsers import StrOutputParser\n"
        "from langchain_core.prompts import ChatPromptTemplate\n"
        "from langchain_openai import ChatOpenAI\n"
        "\n"
        "def render(q):\n"
        "    prompt = ChatPromptTemplate.from_template('{q}')\n"
        "    return prompt.invoke({'q': q})\n"
        "\n"
        "def ask(q):\n"
        "    chain = ChatPromptTemplate.from_template('{q}') | ChatOpenAI() | StrOutputParser()\n"
        "    return chain.invoke({'q': q})\n"
        "\n"
        "def direct(q):\n"
        "    llm = ChatOpenAI(model='gpt-4o-mini').bind(stop=['x'])\n"
        "    return llm.invoke(q)\n"
        "\n"
        "def parse(text):\n"
        "    return StrOutputParser().invoke(text)\n",
        encoding="utf-8",
    )
    llm = labels(scan(tmp_path), "llm_call")
    assert set(llm) == {"langchain call in ask", "langchain call in direct"}


def test_dynamic_calls_are_counted_never_guessed():
    g = scan(FIX / "dynamic_calls")
    # HANDLERS[name](), getattr(...)() and callback(): three calls that cannot be followed
    assert g.stats.unresolved_calls == 3
    functions = labels(g, "function")
    assert "helper_a" not in functions and "helper_b" not in functions  # never guessed
    assert set(functions) == {"run"}


def test_a_file_with_a_syntax_error_is_a_warning_not_a_crash():
    g = scan(FIX / "syntax_error")
    assert [(w.file, w.message) for w in g.warnings] == [
        ("broken.py", "could not be read: syntax error on line 1")
    ]
    assert g.stats.files_scanned == 1 and g.stats.files_skipped == 1
    assert "GET /still-here" in labels(g, "route")


@pytest.mark.parametrize(
    ("data", "kind"),
    [
        (b"x = 1\x00\n", "null byte"),
        (b"x = '\xff\xfe'\n", "bad utf-8"),
        (b"# -*- coding: no-such-codec -*-\nx = 1\n", "unknown encoding"),
    ],
)
def test_bytes_ast_cannot_read_become_warnings(tmp_path, data, kind):
    (tmp_path / "odd.py").write_bytes(data)
    (tmp_path / "fine.py").write_text("def ok():\n    return 1\n")
    g = scan(tmp_path)
    assert [w.file for w in g.warnings] == ["odd.py"], kind
    assert g.warnings[0].message.startswith("could not be read")
    assert g.stats.files_scanned == 1


@pytest.mark.parametrize("error", [RecursionError, MemoryError, ValueError])
def test_parser_failures_become_a_warning_on_that_file(tmp_path, error):
    (tmp_path / "deep.py").write_text("x = 1\n")

    def parser(*_a, **_k):
        raise error("too deep")

    g = scan(tmp_path, parser=parser)
    assert [(w.file, w.message) for w in g.warnings] == [
        ("deep.py", f"could not be read ({error.__name__})")
    ]


def test_ignored_folders_and_tests_by_default(tmp_path):
    route = "from fastapi import FastAPI\napp = FastAPI()\n@app.get('/{0}')\ndef h():\n    pass\n"
    for folder in [
        ".venv",
        "venv",
        "node_modules",
        ".git",
        "__pycache__",
        "build",
        "dist",
        "tests",
    ]:
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "mod.py").write_text(route.format(folder.strip(".")))
    (tmp_path / "test_top.py").write_text(route.format("top-test"))
    (tmp_path / "app.py").write_text(route.format("real"))
    assert set(labels(scan(tmp_path), "route")) == {"GET /real"}
    with_tests = set(labels(scan(tmp_path, Options(include_tests=True)), "route"))
    assert with_tests == {"GET /real", "GET /tests", "GET /top-test"}


def test_file_count_size_and_time_limits_give_a_partial_map(tmp_path):
    for i in range(3):
        (tmp_path / f"m{i}.py").write_text(f"def f{i}():\n    return {i}\n")
    (tmp_path / "big.py").write_text("x = 1\n" * 400)
    few = scan(tmp_path, Options(max_files=2))
    assert few.stats.truncated and few.stats.files_scanned == 2
    assert any("only the first were read" in w.message for w in few.warnings)
    small = scan(tmp_path, Options(max_file_bytes=1000))
    assert ("big.py", "larger than 0 KB, not read") in [(w.file, w.message) for w in small.warnings]
    assert not small.stats.truncated and small.stats.files_skipped == 1
    ticks = iter([0.0, 0.0, 0.0, 99.0, 99.0, 99.0, 99.0])
    slow = scan(tmp_path, Options(time_budget_s=1), clock=lambda: next(ticks))
    assert slow.stats.truncated and slow.stats.files_scanned == 2
    assert any("time limit was reached" in w.message for w in slow.warnings)


def test_ids_are_stable_and_the_output_is_deterministic(tmp_path):
    shutil.copytree(FIX / "llm_helper", tmp_path / "a")
    first = scan(tmp_path / "a").model_dump_json()
    assert scan(tmp_path / "a").model_dump_json() == first


def test_this_repository_scans_to_a_valid_non_empty_map():
    g = scan(ROOT)
    assert g.schema_version == 1 and g.root
    assert set(g.stats.nodes_by_type) == set(NODE_TYPES)
    assert g.stats.files_scanned > 100 and g.stats.nodes_by_type["route"] > 20
    assert not g.stats.truncated
    routes = labels(g, "route")
    assert "GET /api/v1/apps/{app}/code-map" in routes  # this feature finds itself
    assert routes["GET /api/v1/apps/{app}/code-map"].path_complete is True
    text = g.model_dump_json(by_alias=True)
    assert CodeGraph.model_validate_json(text) == g  # the JSON validates against the schema
    assert str(ROOT) not in text and str(ROOT).replace("\\", "/") not in text
    ids = [n.id for n in g.nodes]
    assert len(ids) == len(set(ids))
    known = set(ids)
    assert all(e.from_ in known and e.to in known for e in g.edges)


def test_committed_json_schema_matches_the_model():
    committed = json.loads((ROOT / "docs" / "code-map.schema.json").read_text(encoding="utf-8"))
    current = CodeGraph.model_json_schema(by_alias=True)
    assert committed == current, "run: python scripts/export_ui_openapi.py"
    assert committed["properties"]["schema_version"]["const"] == 1


def test_cli_map_scan_prints_the_same_schema_without_a_server():
    result = CliRunner().invoke(cli_app, ["map", "scan", str(FIX / "celery_enqueue")])
    assert result.exit_code == 0, result.output
    g = CodeGraph.model_validate(json.loads(result.output))
    assert g.root == "celery_enqueue" and g.stats.nodes_by_type["task"] == 2
    assert all(n.runtime is None for n in g.nodes)
    assert '"from"' in result.output  # edges use the schema's key, not the Python name


def test_cli_map_scan_refuses_a_missing_folder(tmp_path):
    result = CliRunner().invoke(cli_app, ["map", "scan", str(tmp_path / "nope")])
    assert result.exit_code == 2
