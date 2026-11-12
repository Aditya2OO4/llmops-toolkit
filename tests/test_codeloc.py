"""App map A1: the SDK records where a step lives (docs/APP_MAP.md 2.2, 2.3, A1 acceptance)."""

from __future__ import annotations

import inspect
import statistics
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from llmops_toolkit import _runtime, codeloc
from llmops_toolkit.config import Settings
from llmops_toolkit.instrumentation import celery as sdk_celery
from llmops_toolkit.instrumentation.llm import track_llm
from llmops_toolkit.spans import span
from tests.test_instrumentation import FakeClient, build_app, flush, sdk  # noqa: F401 - fixture
from tests.test_sdk_core import start

HERE = Path(__file__).resolve()
ROOT = HERE.parent.parent


@pytest.fixture(autouse=True)
def project_root():
    codeloc.configure("relative", str(ROOT))
    yield
    codeloc.configure("relative", None)


def spans_of(client, kind=None) -> list[dict]:
    out = [e for e in flush(client) if e["type"] == "span"]
    return [e for e in out if kind is None or e["kind"] == kind]


def named(client, name: str) -> dict:
    (found,) = [s for s in spans_of(client) if s["name"] == name]
    return found


def absolute(value) -> bool:
    text = str(value)
    return text.startswith(("/", "\\")) or (len(text) > 1 and text[1] == ":") or "\\" in text


# -- the four places a step comes from ------------------------------------------------------------


def test_lo_span_records_the_line_of_the_with_statement(sdk):  # noqa: F811
    line = inspect.currentframe().f_lineno + 1
    with span("retrieve"):
        pass
    attrs = named(sdk, "retrieve")["attrs"]
    assert attrs["code.file"] == "tests/test_codeloc.py"
    assert attrs["code.function"].endswith("test_lo_span_records_the_line_of_the_with_statement")
    assert attrs["code.line"] == line


def test_endpoint_span_records_the_route_function(sdk):  # noqa: F811
    TestClient(build_app()).get("/items/1")
    (http,) = spans_of(sdk, "http_server")
    assert http["attrs"]["code.file"] == "tests/test_instrumentation.py"
    assert http["attrs"]["code.function"].endswith(
        "build_app.<locals>.item"
    )  # the endpoint, not the middleware
    assert http["attrs"]["code.line"] >= 1
    assert list(http["attrs"])[:3] == ["code.function", "code.file", "code.line"]  # reserved first


def test_tracked_llm_call_records_the_decorated_function(sdk):  # noqa: F811
    @track_llm(provider="p", model="m")
    def ask(q):
        return {"usage": {"prompt_tokens": 1, "completion_tokens": 2}}

    ask("hi")
    (sp,) = spans_of(sdk, "llm")
    assert sp["attrs"]["code.file"] == "tests/test_codeloc.py"
    assert sp["attrs"]["code.function"].endswith(
        "test_tracked_llm_call_records_the_decorated_function.<locals>.ask"
    )
    assert sp["attrs"]["code.line"] == ask.__wrapped__.__code__.co_firstlineno


def test_a_decorator_run_before_init_still_gets_the_root_set_later(sdk):  # noqa: F811
    codeloc.configure("relative", "/somewhere/else")  # decorated while the root was elsewhere

    @track_llm(provider="p", model="m")
    def ask(q):
        return {"usage": {"prompt_tokens": 1, "completion_tokens": 1}}

    codeloc.configure("relative", str(ROOT))  # init() runs later
    ask("hi")
    (sp,) = spans_of(sdk, "llm")
    assert sp["attrs"]["code.file"] == "tests/test_codeloc.py"


def test_celery_task_records_the_task_function(sdk):  # noqa: F811
    def send_email(user_id):
        return user_id

    task = SimpleNamespace(name="send_email", run=send_email, request=SimpleNamespace(headers=None))
    sdk_celery._prerun(task_id="t1", task=task)
    sdk_celery._postrun(task_id="t1", task=task, retval=None, state="SUCCESS")
    (sp,) = spans_of(sdk, "task")
    assert sp["attrs"]["code.file"] == "tests/test_codeloc.py"
    assert sp["attrs"]["code.function"].endswith("send_email")


# -- privacy: never an absolute path, nothing from outside the project ----------------------------


def test_no_recorded_value_is_ever_an_absolute_path(sdk):  # noqa: F811
    with span("a"):
        pass
    TestClient(build_app()).get("/items/1")
    for sp in spans_of(sdk):
        for key in ("code.file", "code.function"):
            assert not absolute(sp["attrs"].get(key, "")), sp["attrs"]
        assert str(ROOT) not in str(sp["attrs"])


@pytest.mark.parametrize(
    ("root", "filename", "expected"),
    [
        ("/srv/app", "/srv/app/pkg/mod.py", "pkg/mod.py"),
        ("C:\\work\\app", "C:\\work\\app\\pkg\\mod.py", "pkg/mod.py"),  # Windows-style, on any OS
        ("C:\\work\\app", "c:\\WORK\\app\\pkg\\mod.py", "pkg/mod.py"),  # Windows ignores case
        ("/srv/app", "/usr/lib/python3.12/json/__init__.py", None),  # outside the root
        (
            "/srv/app",
            "/srv/app/.venv/lib/python3.12/site-packages/x/y.py",
            None,
        ),  # installed package
        ("C:\\work\\app", "C:\\work\\app\\.venv\\Lib\\site-packages\\x\\y.py", None),
        ("/srv/app", "/srv/app/../other/z.py", None),
        ("/srv/app", "<string>", None),
        ("/srv/app", "<frozen importlib._bootstrap>", None),
        ("/srv/app", "", None),
        (
            "/srv/app",
            "/srv/app/" + "d/" * 120 + "x.py",
            None,
        ),  # longer than the 200 character limit
    ],
)
def test_relative_file(root, filename, expected):
    assert codeloc.relative_file(filename, root) == expected


def test_a_function_outside_the_project_root_sends_no_code_keys(sdk):  # noqa: F811
    codeloc.configure("relative", str(ROOT / "docs"))  # this test file is now outside the root
    with span("work"):
        pass
    assert not any(k.startswith("code.") for k in named(sdk, "work")["attrs"])


def test_library_code_is_never_described():
    import json

    assert codeloc.function_attrs(json.dumps) == {}
    assert codeloc.function_attrs(len) == {}  # a built-in has no code object
    assert codeloc.function_attrs(None) == {}


def test_off_sends_none_of_the_three_keys(sdk):  # noqa: F811
    codeloc.configure("off", str(ROOT))
    with span("work"):
        pass
    TestClient(build_app()).get("/items/1")
    spans = spans_of(sdk)
    assert spans
    for sp in spans:
        assert not any(k in sp["attrs"] for k in ("code.function", "code.file", "code.line"))


def test_off_through_the_setting_and_the_runtime_start(monkeypatch):
    monkeypatch.setenv("LLMOPS_CODE_LOCATION", "off")
    assert Settings().code_location == "off"
    monkeypatch.delenv("LLMOPS_CODE_LOCATION")
    assert Settings().code_location == "relative"  # the default: zero setup
    start(FakeClient(), code_location="off")  # _runtime.start applies it
    try:
        assert codeloc.function_attrs(test_off_through_the_setting_and_the_runtime_start) == {}
    finally:
        _runtime.shutdown(0.5)


# -- resilience -----------------------------------------------------------------------------------


def test_a_failing_frame_lookup_still_emits_the_span(sdk, monkeypatch):  # noqa: F811
    def boom(depth):
        raise ValueError("no frames here")

    monkeypatch.setattr(codeloc, "_frame", boom)
    with span("work"):
        pass
    assert not any(k.startswith("code.") for k in named(sdk, "work")["attrs"])


def test_a_failing_path_check_still_emits_the_span(sdk, monkeypatch):  # noqa: F811
    def boom(filename, root):
        raise ZeroDivisionError

    monkeypatch.setattr(codeloc, "_relative", boom)
    codeloc._cache.clear()
    with span("work"):
        pass
    assert not any(k.startswith("code.") for k in named(sdk, "work")["attrs"])


# -- developer control and the 32-key limit -------------------------------------------------------


def test_step_label_is_kept_first_and_cut_at_80_characters(sdk):  # noqa: F811
    with span("retrieve", attrs={"other": 1, "step.label": "x" * 200}):
        pass
    attrs = named(sdk, "retrieve")["attrs"]
    keys = list(attrs)
    assert keys.index("step.label") < keys.index("other")
    assert attrs["step.label"] == "x" * 80


def test_values_the_developer_wrote_win_over_the_guess(sdk):  # noqa: F811
    with span("work", attrs={"code.function": "my.custom.name"}):
        pass
    attrs = named(sdk, "work")["attrs"]
    assert attrs["code.function"] == "my.custom.name"
    assert attrs["code.file"] == "tests/test_codeloc.py"


def test_the_reserved_keys_survive_the_32_key_limit(sdk):  # noqa: F811
    many = {f"k{i:02d}": i for i in range(40)}
    with span("big", attrs=many):
        pass
    attrs = named(sdk, "big")["attrs"]
    assert len(attrs) == 32
    assert {"code.function", "code.file", "code.line"} <= set(attrs)
    assert "k00" in attrs and "k39" not in attrs


# -- cost -----------------------------------------------------------------------------------------


def test_overhead_per_span_is_small(capsys):
    """Report the cost of the location lookup per `lo.span`; gate at 20 microseconds."""
    codeloc.caller_attrs(0)  # warm the path cache

    def once() -> float:
        t0 = time.perf_counter()
        for _ in range(20_000):
            codeloc.merge(None, codeloc.caller_attrs(0))
        return (time.perf_counter() - t0) / 20_000 * 1e6

    best = statistics.median(once() for _ in range(5))
    with capsys.disabled():
        print(f"\ncodeloc overhead per lo.span: {best:.2f} microseconds (gate 20)")
    assert best < 20
