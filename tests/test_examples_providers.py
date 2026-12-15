"""The OpenAI, Anthropic and LangChain examples, with stand-ins for the provider libraries.

The stand-ins return objects shaped like the real SDK responses (attributes, not dicts), so these
tests prove the examples record each call with its token counts without any API key or network.
"""

from __future__ import annotations

import importlib
import re
import sys
import types
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

import llmops_toolkit as lo
from tests.test_infra import events_of, sdk  # noqa: F401 - fixture

ANSWER = "Retrieval-augmented generation looks things up first. Then it answers."


def _openai_module() -> types.ModuleType:
    class OpenAI:
        def __init__(self, **kw):
            create = lambda **kw: NS(  # noqa: E731
                choices=[NS(message=NS(content=ANSWER))],
                usage=NS(prompt_tokens=31, completion_tokens=17, total_tokens=48),
            )
            self.chat = NS(completions=NS(create=create))

    return types.SimpleNamespace(OpenAI=OpenAI)  # type: ignore[return-value]


def _anthropic_module() -> types.ModuleType:
    class Anthropic:
        def __init__(self, **kw):
            create = lambda **kw: NS(  # noqa: E731
                content=[NS(type="text", text=ANSWER)],
                usage=NS(input_tokens=29, output_tokens=15),
            )
            self.messages = NS(create=create)

    return types.SimpleNamespace(Anthropic=Anthropic)  # type: ignore[return-value]


def _langchain_modules() -> dict[str, types.ModuleType]:
    class Chain:
        def invoke(self, values):
            assert "question" in values
            return NS(content=ANSWER, usage_metadata={"input_tokens": 33, "output_tokens": 19})

    class Prompt:
        @classmethod
        def from_messages(cls, messages):
            return cls()

        def __or__(self, model):
            return Chain()

    return {
        "langchain_core": types.ModuleType("langchain_core"),
        "langchain_core.prompts": NS(ChatPromptTemplate=Prompt),  # type: ignore[dict-item]
        "langchain_openai": NS(ChatOpenAI=lambda **kw: object()),  # type: ignore[dict-item]
    }


CASES = {
    "openai_app": ({"openai": _openai_module()}, "openai", (31, 17)),
    "anthropic_app": ({"anthropic": _anthropic_module()}, "anthropic", (29, 15)),
    "langchain_app": (_langchain_modules(), "openai", (33, 19)),
}


@pytest.mark.parametrize("name", sorted(CASES))
def test_example_records_the_call_with_tokens(name, sdk, monkeypatch):  # noqa: F811
    modules, provider, (tokens_in, tokens_out) = CASES[name]
    for mod_name, mod in modules.items():
        monkeypatch.setitem(sys.modules, mod_name, mod)
    # The module calls lo.init() on import; keep the test's event recorder instead.
    monkeypatch.setattr(lo, "init", lambda *a, **kw: lo.get_settings())
    module_name = f"examples.{name}.app"
    monkeypatch.delitem(sys.modules, module_name, raising=False)
    app = importlib.import_module(module_name).app

    r = TestClient(app).post("/ask", json={"question": "What is RAG?"})

    assert r.status_code == 200 and r.json() == {"answer": ANSWER}
    calls = events_of(sdk, "llm")
    assert len(calls) == 1
    call = calls[0]
    assert call["provider"] == provider and call["prompt_version"] == "ask-v1"
    assert (call["input_tokens"], call["output_tokens"]) == (tokens_in, tokens_out)
    assert not call.get("error")
    routes = [
        e["attrs"].get("http.route") for e in events_of(sdk, "span") if e["kind"] == "http_server"
    ]
    assert routes == ["/ask"]


def test_provider_examples_use_only_the_public_api():
    public = {"init", "instrument_fastapi", "instrument_celery", "track_llm", "span"}
    for name in CASES:
        src = Path(f"examples/{name}/app.py").read_text(encoding="utf-8")
        used = set(re.findall(r"\blo\.(\w+)", src))
        assert used <= public, (name, used - public)
