"""Phase 9: LLM-as-judge and retrieval evaluators."""

from __future__ import annotations

from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from examples.fake_llm import app as fake
from llmops_server.schemas import parse_event
from llmops_toolkit import _runtime
from llmops_toolkit.eval import dataset as ds_mod
from llmops_toolkit.eval import runner
from llmops_toolkit.eval.evaluators import judge, registry
from llmops_toolkit.eval.evaluators.registry import Context
from tests.test_sdk_core import FakeClient, start

CTX = "Retrieval-augmented generation combines retrieval of documents with text generation."


@pytest.fixture
def fake_llm(monkeypatch):
    """Route every httpx.post (judge + demo pipeline) to the in-process fake LLM."""
    client = TestClient(fake.app)
    calls: list[dict] = []

    def post(url, json=None, headers=None, timeout=None):
        calls.append({"url": url, "json": json, "headers": headers or {}})
        return client.post("/v1/chat/completions", json=json)

    monkeypatch.setattr(httpx, "post", post)  # the demo pipeline
    monkeypatch.setattr(judge, "_client", lambda: SimpleNamespace(post=post))  # the judge
    monkeypatch.setenv("LLMOPS_JUDGE_PROVIDER", "fake")
    monkeypatch.setenv("LLMOPS_JUDGE_MODEL", "fake-judge")
    monkeypatch.setenv("LLMOPS_JUDGE_BASE_URL", "http://fake/v1")
    return calls


def ctx(output, inp=None, expect=None, **params) -> Context:
    case = ds_mod.Case("c1", inp if inp is not None else {"question": "What is RAG?"}, expect or {})
    return Context(case, output, 0.1, params)


# ---- judge -------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("text", "score", "reason"),
    [
        ('{"score": 4, "reason": "mostly"}', 4, "mostly"),
        ('Sure! ```json\n{"score": "2"}\n```', 2, None),
        ("Score: 5/5", 5, None),
    ],
)
def test_parse_reply(text, score, reason):
    assert judge.parse_reply(text) == (score, reason)


def test_parse_reply_without_score_raises():
    with pytest.raises(judge.JudgeError):
        judge.parse_reply("no idea")


def test_rubric_versions_and_hashes_are_pinned():
    hashes = {name: r.prompt_hash for name, r in judge.RUBRICS.items()}
    assert set(hashes) == {"faithfulness", "relevance"}
    assert all(len(h) == 16 for h in hashes.values()) and len(set(hashes.values())) == 2
    assert judge.RUBRICS["faithfulness"].prompt_hash == hashes["faithfulness"]  # deterministic


def test_faithfulness_scores_grounded_vs_ungrounded(fake_llm):
    good = registry.get("faithfulness")(ctx({"answer": CTX + " [1]", "contexts": [CTX]}))
    assert good.raw == 5 and good.value == 1.0 and good.passed
    assert good.meta["judge.model"] == "fake-judge" and good.meta["judge.rubric_version"] == "1"
    assert good.meta["judge.prompt_hash"] == judge.RUBRICS["faithfulness"].prompt_hash
    bad = registry.get("faithfulness")(ctx({"answer": "this is a fake reply", "contexts": [CTX]}))
    assert bad.raw == 1 and bad.value == 0.0 and not bad.passed
    body = fake_llm[0]["json"]
    assert body["model"] == "fake-judge" and body["temperature"] == 0
    assert "<context>" in body["messages"][1]["content"]


def test_relevance_and_min_score(fake_llm):
    score = registry.get("relevance")(ctx({"answer": "RAG means retrieval plus generation"}))
    assert score.raw == 5 and score.passed
    off = registry.get("relevance")(ctx({"answer": "the weather is nice"}, min_score=2))
    assert off.raw == 1 and not off.passed


def test_judge_skips_when_nothing_to_judge(fake_llm):
    assert registry.get("faithfulness")(ctx({"answer": "x"})) is None  # no contexts
    assert registry.get("relevance")(ctx("x", inp={"other": 1})) is None  # no question
    assert fake_llm == []


def test_judge_call_is_traced_with_metadata(fake_llm):
    client = FakeClient()
    start(client)
    from llmops_toolkit.spans import span

    with span("case") as parent:
        registry.get("relevance")(ctx({"answer": "RAG is retrieval"}))
    _runtime.shutdown(5)
    events = client.events
    spans = {e["name"]: e for e in events if e["type"] == "span"}
    js = spans["judge relevance"]
    assert js["trace_id"] == parent.trace_id and js["parent_id"] == parent.span_id
    assert js["attrs"]["judge.model"] == "fake-judge" and js["attrs"]["judge.score"] == 5
    assert js["attrs"]["judge.prompt_hash"] == judge.RUBRICS["relevance"].prompt_hash
    llm = next(e for e in events if e["type"] == "llm")
    parse_event(llm)
    assert llm["model"] == "fake-judge" and llm["prompt_version"] == "judge-relevance-v1"
    assert llm["trace_id"] == parent.trace_id and llm["input_tokens"] > 0


def test_judge_retries_429_then_succeeds(monkeypatch):
    replies = [
        httpx.Response(429, headers={"retry-after": "1"}),
        httpx.Response(200, json={"choices": [{"message": {"content": '{"score": 3}'}}]}),
    ]
    sent: list = []

    def post(url, json=None, headers=None, timeout=None):
        sent.append(headers)
        resp = replies.pop(0)
        resp.request = httpx.Request("POST", url)
        return resp

    monkeypatch.setattr(judge, "_client", lambda: SimpleNamespace(post=post))
    monkeypatch.setattr(judge.time, "sleep", lambda s: None)
    monkeypatch.setenv("GROQ_API_KEY", "gsk-test")
    score = judge.ask_judge("relevance", {"question": "q", "answer": "a"})
    assert score.raw == 3 and score.value == 0.5 and len(sent) == 2
    assert sent[0]["Authorization"] == "Bearer gsk-test"  # <PROVIDER>_API_KEY fallback


def test_judge_failure_scores_zero_in_a_run(monkeypatch):
    def down(*a, **k):
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(judge, "_client", lambda: SimpleNamespace(post=down))
    monkeypatch.setattr(judge.time, "sleep", lambda s: None)
    ds = ds_mod.parse(
        {
            "name": "j",
            "target": "x:y",
            "evaluators": ["relevance"],
            "cases": [{"id": "a", "input": {"question": "What is RAG?"}}],
        }
    )
    result = runner.run(ds, target=lambda inp: "RAG is retrieval")
    score = result.cases[0].scores["relevance"]
    assert score.value == 0 and not score.passed and "ConnectError" in score.reason


# ---- retrieval -----------------------------------------------------------------------------
def test_recall_at_k():
    recall = registry.get("recall_at_k")
    out = {"retrieved": ["a", "x", "b"]}
    assert recall(ctx(out, expect={"relevant": ["a", "b"]})).value == 1.0
    half = recall(ctx(out, expect={"relevant": ["a", "b"]}, k=1))
    assert half.value == 0.5 and not half.passed and "b" in half.reason
    assert recall(ctx(out)) is None  # no `relevant` -> skipped
    custom = recall(ctx({"docs": ["b"]}, expect={"relevant": ["b"]}, retrieved_field="docs"))
    assert custom.value == 1.0


def test_context_precision_is_rank_aware():
    precision = registry.get("context_precision")
    rel = {"relevant": ["a", "b"]}
    assert precision(ctx({"retrieved": ["a", "b", "x"]}, expect=rel)).value == 1.0
    late = precision(ctx({"retrieved": ["x", "a", "b"]}, expect=rel))
    assert late.value == pytest.approx((1 / 2 + 2 / 3) / 2) and "x" in late.reason
    assert precision(ctx({"retrieved": []}, expect=rel)).value == 0.0
    assert precision(ctx({"retrieved": ["x"]}, expect=rel)).value == 0.0


def test_judge_reuses_one_http_client_per_process():
    judge._clients.clear()
    first = judge._client()
    assert judge._client() is first
    judge._clients.clear()
    assert judge._client() is not first
