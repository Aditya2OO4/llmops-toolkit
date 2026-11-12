"""review-1 F-022: no use of APIs deprecated in Python 3.14 (asyncio.iscoroutinefunction)."""

from __future__ import annotations

import ast
import inspect
import warnings
from pathlib import Path

import llmops_toolkit as lo
from llmops_toolkit.instrumentation.llm import track_llm

ROOT = Path(lo.__file__).resolve().parent.parent


def test_the_packages_do_not_call_asyncio_iscoroutinefunction():
    hits = []
    for pkg in ("llmops_toolkit", "llmops_server", "llmops_cli"):
        for path in (ROOT / pkg).rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Attribute) and node.attr in {
                    "iscoroutinefunction",
                    "markcoroutinefunction",
                }:
                    if isinstance(node.value, ast.Name) and node.value.id == "asyncio":
                        hits.append(f"{path.name}:{node.lineno}")
    assert hits == []


def test_decorating_async_and_sync_functions_raises_no_warning():
    with warnings.catch_warnings():
        warnings.simplefilter("error")

        @track_llm(provider="p", model="m")
        async def a():
            return {}

        @track_llm(provider="p", model="m")
        def s():
            return {}

    assert inspect.iscoroutinefunction(a) and callable(s)
