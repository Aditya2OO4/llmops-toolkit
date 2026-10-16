"""Deterministic evaluators (no LLM): valid_json, citation_present, keyword_match, deny_list,
latency_budget, schema_match. Each reads its settings from the case `expect` or the
dataset-level evaluator params, and returns None when it does not apply to a case."""

from __future__ import annotations

import json
import re

from llmops_toolkit.eval.evaluators.registry import Context, Score, evaluator
from llmops_toolkit.eval.evaluators.schema import validate

# [1], [12], [source], (Smith, 2020), (Smith et al., 2020) or a URL
_CITATION = re.compile(
    r"\[\d{1,3}\]|\[source[^\]]*\]|\([A-Z][A-Za-z-]+(?: et al\.)?,? \d{4}\)|https?://\S+", re.I
)


@evaluator("valid_json")
def valid_json(ctx: Context) -> Score:
    if isinstance(ctx.output, (dict, list)):
        return Score(1.0, True)
    try:
        json.loads(ctx.output if isinstance(ctx.output, str) else "")
        return Score(1.0, True)
    except ValueError as exc:
        return Score(0.0, False, f"not JSON: {exc}")


@evaluator("citation_present")
def citation_present(ctx: Context) -> Score | None:
    if not ctx.setting("must_cite", True):
        return None
    found = _CITATION.findall(ctx.text)
    if found:
        return Score(1.0, True, raw=float(len(found)))
    return Score(0.0, False, "no citation like [1], (Author, 2020) or a URL", raw=0.0)


@evaluator("keyword_match")
def keyword_match(ctx: Context) -> Score | None:
    keywords = ctx.setting("contains")
    if not keywords:
        return None
    text = ctx.text.lower()
    missing = [k for k in keywords if str(k).lower() not in text]
    value = 1 - len(missing) / len(keywords)
    threshold = float(ctx.setting("min_fraction", 1.0))
    reason = f"missing: {', '.join(map(str, missing))}" if missing else None
    return Score(value, value >= threshold, reason)


@evaluator("deny_list")
def deny_list(ctx: Context) -> Score | None:
    words = list(ctx.params.get("words") or []) + list(ctx.case.expect.get("deny") or [])
    if not words:
        return None
    text = ctx.text.lower()
    hits = [w for w in words if str(w).lower() in text]
    if hits:
        return Score(0.0, False, f"contains denied: {', '.join(map(str, hits))}")
    return Score(1.0, True)


@evaluator("latency_budget")
def latency_budget(ctx: Context) -> Score | None:
    budget = ctx.setting("max_latency_s")
    if budget is None:
        return None
    budget = float(budget)
    if ctx.latency_s <= budget:
        return Score(1.0, True, raw=ctx.latency_s)
    reason = f"{ctx.latency_s:.2f}s > budget {budget:.2f}s"
    return Score(budget / ctx.latency_s, False, reason, raw=ctx.latency_s)


@evaluator("schema_match")
def schema_match(ctx: Context) -> Score | None:
    schema = ctx.setting("schema")
    if not isinstance(schema, dict):
        return None
    output = ctx.output
    if isinstance(output, str):
        try:
            output = json.loads(output)
        except ValueError:
            return Score(0.0, False, "output is not JSON")
    error = validate(output, schema)
    return Score(0.0, False, error) if error else Score(1.0, True)
