"""Retrieval evaluators (no LLM): recall_at_k, context_precision.

Both compare the ranked document ids the target retrieved (output `retrieved`) with the
case's `expect: {relevant: [...]}`; cases without `relevant` are skipped.
"""

from __future__ import annotations

from llmops_toolkit.eval.evaluators.registry import Context, Score, evaluator


def _setup(ctx: Context) -> tuple[list[str], set[str], int] | None:
    relevant = ctx.setting("relevant")
    if not relevant:
        return None
    k = int(ctx.setting("k", 5))
    return ctx.retrieved[:k], {str(r) for r in relevant}, k


@evaluator("recall_at_k")
def recall_at_k(ctx: Context) -> Score | None:
    """Fraction of the relevant documents found in the top k."""
    setup = _setup(ctx)
    if setup is None:
        return None
    top, relevant, k = setup
    found = relevant.intersection(top)
    value = len(found) / len(relevant)
    missing = sorted(relevant - found)
    reason = f"not in top {k}: {', '.join(missing)}" if missing else None
    return Score(value, value >= float(ctx.setting("min_recall", 1.0)), reason, raw=float(k))


@evaluator("context_precision")
def context_precision(ctx: Context) -> Score | None:
    """Rank-aware precision of the top k: mean of precision@i at each relevant position."""
    setup = _setup(ctx)
    if setup is None:
        return None
    top, relevant, k = setup
    if not top:
        return Score(0.0, False, "nothing retrieved")
    hits, total = 0, 0.0
    for i, doc in enumerate(top, start=1):
        if doc in relevant:
            hits += 1
            total += hits / i
    value = total / hits if hits else 0.0
    noise = [d for d in top if d not in relevant]
    reason = f"irrelevant in top {k}: {', '.join(noise)}" if noise else None
    return Score(value, value >= float(ctx.setting("min_precision", 0.5)), reason)
