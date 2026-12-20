"""Lay what the running app did on the code map (docs/APP_MAP.md Part 2, "Joining what ran").

Join keys are the App map's step identities (appmap/steps.py), nothing new:
- route    <- http_server step: key `METHOD /route/template`; else the handler's `code.function`
- task     <- task step: the Celery task name; else the task's `code.function`
- llm_call <- llm step: `code.function` of the function wrapped by lo.track_llm

A match counts only when it is one part to one step. Anything ambiguous is no match. Steps that
match no part are returned as `unmapped`, never dropped. Functions, databases and outside HTTP
calls carry no code location at runtime: they are `not_joinable`, never "never seen running".
"""

from __future__ import annotations

from collections import defaultdict

from llmops_server.api_ui.models_code_map import UnmappedStep
from llmops_server.appmap.runtime import RuntimeStep
from llmops_server.codemap.schema import CodeGraph, CodeNode, CodeNodeRuntime
from llmops_server.registry import clean_method, clean_route

RUNTIME_KIND = {"route": "http_server", "task": "task", "llm_call": "llm"}


def same_function(static: str | None, runtime: str | None) -> bool:
    """`app.main.search` and `main.search` are one function: the running app's module names
    depend on the folder it was started from. Whole dotted parts only."""
    if not static or not runtime:
        return False
    return static == runtime or static.endswith("." + runtime) or runtime.endswith("." + static)


def _candidates(n: CodeNode, steps: list[RuntimeStep]) -> list[RuntimeStep]:
    if n.type == "route":
        method = clean_method(n.method or "")
        if n.path_complete and n.path:
            key = f"{method} {clean_route(n.path)}"
            hit = [s for s in steps if s.key == key]
            if hit:
                return hit
        return [
            s
            for s in steps
            if same_function(n.function, s.function) and s.key.split(" ", 1)[0] == method
        ]
    if n.type == "task":
        hit = [s for s in steps if s.key == n.task_name]
        return hit or [s for s in steps if same_function(n.function, s.function)]
    return [s for s in steps if same_function(n.function, s.function)]  # llm_call


def _seen(s: RuntimeStep) -> CodeNodeRuntime:
    return CodeNodeRuntime(
        status="seen",
        step_id=s.step_id,
        calls=s.calls,
        failed=s.errors,
        failed_ratio=round(s.errors / s.calls, 4) if s.calls else 0.0,
        typical_ms=s.typical_ms,
        slow_ms=s.slow_ms,
        cost_usd=s.cost_usd,
        input_tokens=s.input_tokens,
        output_tokens=s.output_tokens,
    )


def _unseen(n: CodeNode, kinds_present: set[str]) -> CodeNodeRuntime:
    if n.type == "llm_call":
        # lo.track_llm on the function itself proves it would have been recorded
        return CodeNodeRuntime(status="never_seen" if n.tracked else "not_tracked",
                               reason=None if n.tracked else "not_wrapped")  # fmt: skip
    if RUNTIME_KIND[n.type] not in kinds_present:
        return CodeNodeRuntime(status="no_data", reason="kind_missing")
    return CodeNodeRuntime(status="never_seen")


def join(graph: CodeGraph, steps: list[RuntimeStep]) -> tuple[CodeGraph, list[UnmappedStep]]:
    """A copy of the graph with `runtime` filled on every part, and the steps no part claimed."""
    out = graph.model_copy(deep=True)
    if not steps:
        for n in out.nodes:
            n.runtime = CodeNodeRuntime(status="no_data", reason="no_app_data")
        return out, []
    present = {s.kind for s in steps}  # before by_kind (a defaultdict) gains empty kinds
    by_kind: dict[str, list[RuntimeStep]] = defaultdict(list)
    for s in steps:
        by_kind[s.kind].append(s)
    found: dict[str, list[RuntimeStep]] = {}
    claims: dict[str, int] = defaultdict(int)
    for n in out.nodes:
        if n.type in RUNTIME_KIND:
            found[n.id] = list(
                {s.step_id: s for s in _candidates(n, by_kind[RUNTIME_KIND[n.type]])}.values()
            )
            for s in found[n.id]:
                claims[s.step_id] += 1
    matched: set[str] = set()
    for n in out.nodes:
        hits = found.get(n.id)
        if hits is None:
            n.runtime = CodeNodeRuntime(status="not_joinable", reason="no_identity")
        elif len(hits) == 1 and claims[hits[0].step_id] == 1:
            n.runtime = _seen(hits[0])
            matched.add(hits[0].step_id)
        elif hits:
            n.runtime = CodeNodeRuntime(status="not_joinable", reason="ambiguous")
        else:
            n.runtime = _unseen(n, present)
    unmapped = [
        UnmappedStep(
            step_id=s.step_id,
            kind=s.kind,
            title=s.title,
            calls=s.calls,
            reason="ambiguous" if claims[s.step_id] > 1 else "not_found",
        )
        for s in steps
        if s.kind in RUNTIME_KIND.values() and s.step_id not in matched
    ]
    return out, sorted(unmapped, key=lambda u: (-u.calls, u.title))
