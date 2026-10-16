from __future__ import annotations

import pytest

from llmops_toolkit.eval.dataset import Case
from llmops_toolkit.eval.evaluators import registry
from llmops_toolkit.eval.evaluators.registry import Context, Score
from llmops_toolkit.eval.evaluators.schema import validate


def score(name, output, expect=None, params=None, latency=0.1) -> Score | None:
    ctx = Context(Case("c1", {}, expect or {}), output, latency, params or {})
    return registry.get(name)(ctx)


def test_registry_has_the_six_deterministic_evaluators():
    assert {
        "valid_json",
        "citation_present",
        "keyword_match",
        "deny_list",
        "latency_budget",
        "schema_match",
    } <= registry.names()


def test_score_is_clamped_and_reason_truncated():
    assert Score(1.7, True).value == 1.0 and Score(-1, False).value == 0.0
    assert Score(float("nan"), False).value == 0.0
    assert len(Score(1, True, "x" * 5000).reason) == 1024


def test_context_text_prefers_answer_field():
    assert Context(Case("c", {}), {"answer": "A", "x": 1}, 0).text == "A"
    assert Context(Case("c", {}), "plain", 0).text == "plain"
    assert Context(Case("c", {}), [1, 2], 0).text == "[1, 2]"


def test_valid_json():
    assert score("valid_json", {"a": 1}).passed
    assert score("valid_json", '{"a": 1}').passed
    bad = score("valid_json", "not json")
    assert not bad.passed and bad.value == 0 and "not JSON" in bad.reason


@pytest.mark.parametrize(
    "text",
    ["See [1].", "as shown (Smith, 2020)", "(Lee et al., 2019)", "https://x.org/a", "[source: kb]"],
)
def test_citation_present_accepts_common_styles(text):
    assert score("citation_present", text).passed


def test_citation_present_missing_and_not_required():
    assert not score("citation_present", "no refs here").passed
    assert score("citation_present", "no refs", expect={"must_cite": False}) is None


def test_keyword_match_fraction_threshold_and_not_applicable():
    s = score("keyword_match", "Retrieval only", expect={"contains": ["retrieval", "generation"]})
    assert s.value == 0.5 and not s.passed and "generation" in s.reason
    lenient = score(
        "keyword_match",
        "Retrieval only",
        expect={"contains": ["retrieval", "generation"], "min_fraction": 0.5},
    )
    assert lenient.passed
    assert score("keyword_match", "x") is None


def test_deny_list_combines_dataset_and_case_words():
    s = score("deny_list", "As an AI, I refuse", params={"words": ["as an ai"]})
    assert not s.passed and "as an ai" in s.reason
    assert not score("deny_list", "secret sauce", expect={"deny": ["secret"]}).passed
    assert score("deny_list", "fine", params={"words": ["bad"]}).passed
    assert score("deny_list", "anything") is None


def test_latency_budget_partial_credit():
    ok = score("latency_budget", "x", params={"max_latency_s": 2}, latency=1.0)
    assert ok.passed and ok.raw == 1.0
    slow = score("latency_budget", "x", expect={"max_latency_s": 1}, latency=4.0)
    assert not slow.passed and slow.value == 0.25
    assert score("latency_budget", "x") is None


SCHEMA = {
    "type": "object",
    "required": ["answer", "sources"],
    "properties": {
        "answer": {"type": "string", "minLength": 1},
        "sources": {"type": "array", "minItems": 1, "items": {"type": "string"}},
        "score": {"type": "number"},
        "kind": {"enum": ["a", "b"]},
    },
}


def test_schema_validator():
    good = {"answer": "x", "sources": ["u"], "score": 1, "kind": "a"}
    assert validate(good, SCHEMA) is None
    assert "missing required 'sources'" in validate({"answer": "x"}, SCHEMA)
    assert "$.sources[0]" in validate({"answer": "x", "sources": [1]}, SCHEMA)
    assert "fewer than 1" in validate({"answer": "x", "sources": []}, SCHEMA)
    assert "shorter than" in validate({"answer": "", "sources": ["u"]}, SCHEMA)
    assert "not in" in validate({**good, "kind": "z"}, SCHEMA)
    assert "expected number" in validate({**good, "score": True}, SCHEMA)  # bool is not a number
    assert validate(None, {"type": ["string", "null"]}) is None


def test_schema_match_evaluator():
    assert score(
        "schema_match", {"answer": "x", "sources": ["u"]}, params={"schema": SCHEMA}
    ).passed
    assert score(
        "schema_match", '{"answer": "x", "sources": ["u"]}', params={"schema": SCHEMA}
    ).passed
    assert not score("schema_match", "not json", params={"schema": SCHEMA}).passed
    assert score("schema_match", {}) is None
