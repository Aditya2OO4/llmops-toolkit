"""Quality rules: QUAL-001 drop between prompt versions (test runs), QUAL-002 live drift.

Eval runs belong to an app, not to one environment (the Answer quality vital reads them the same
way), so these findings appear in every environment of the app.
"""

from __future__ import annotations

from llmops_server.insights import data
from llmops_server.insights import templates as t
from llmops_server.insights.model import DAY, Ctx, Finding
from llmops_server.insights.rules import rule


@rule("QUAL-001", requires=8)
def version_drop(ctx: Ctx) -> list[Finding]:
    p = ctx.rule("QUAL-001")
    versions = data.latest_runs_by_version(ctx.conn, ctx.app, "offline")
    if len(versions) < 2:
        return []
    (b, run_b), (a, run_a) = versions[0], versions[1]
    new, old = data.run_means(ctx.conn, run_b), data.run_means(ctx.conn, run_a)
    out = []
    for evaluator, (mean_b, cases_b) in sorted(new.items()):
        if evaluator not in old:
            continue
        mean_a, cases_a = old[evaluator]
        if min(cases_a, cases_b) < p["min_cases"] or mean_a - mean_b < p["min_drop"]:
            continue
        label = t.check_label(evaluator)
        out.append(
            Finding(
                rule_id="QUAL-001",
                subject=f"{evaluator}:{a}:{b}",
                severity="action",
                title=t.quality_drop(evaluator, a, b, mean_a * 100, mean_b * 100),
                why_it_matters=(
                    f"The answers from prompt version {b} do worse on '{label}' than {a} did."
                ),
                what_to_check=[
                    f"Compare {a} and {b} on Quality",
                    "Read the test cases that got worse",
                    f"Consider switching back to {a} until it is fixed",
                ],
                numbers={
                    "score_a": round(mean_a * 100, 1),
                    "score_b": round(mean_b * 100, 1),
                    "cases_a": cases_a,
                    "cases_b": cases_b,
                },
                links=[
                    {
                        "kind": "quality",
                        "label": f"Compare {a} and {b}",
                        "query": {"a": a, "b": b},
                    }
                ],
                how_decided=(
                    f"The newest prompt version ({b}) scores {mean_a - mean_b:.2f} lower than "
                    f"{a} on '{label}' (the rule flags {p['min_drop']:.2f} or more), with "
                    f"{cases_b} and {cases_a} test cases (at least {p['min_cases']} each)."
                ),
            )
        )
    return out


@rule("QUAL-002", requires=12)
def live_drift(ctx: Ctx) -> list[Finding]:
    p = ctx.rule("QUAL-002")
    start, end = ctx.window(p["window_min"])
    now = data.online_means(ctx.conn, ctx.app, start, end)
    week = data.online_means(ctx.conn, ctx.app, start - 7 * DAY, start)
    out = []
    for evaluator, (mean, samples) in sorted(now.items()):
        if evaluator not in week:
            continue
        usual, usual_samples = week[evaluator]
        if min(samples, usual_samples) < p["min_samples"] or usual - mean < p["min_drop"]:
            continue
        label = t.check_label(evaluator)
        out.append(
            Finding(
                rule_id="QUAL-002",
                subject=evaluator,
                severity="look",
                title=t.live_drift(evaluator, mean * 100, usual * 100),
                why_it_matters=f"Real answers are doing worse than usual on '{label}'.",
                what_to_check=[
                    "Check whether a new prompt version or model started being used",
                    "Read some recent answers on Quality",
                ],
                numbers={
                    "score": round(mean * 100, 1),
                    "usual_score": round(usual * 100, 1),
                    "samples": samples,
                },
                links=[{"kind": "quality", "label": "Open quality", "query": {}}],
                how_decided=(
                    f"The live sample over the last {p['window_min']} minutes scores "
                    f"{usual - mean:.2f} lower than the 7 days before on '{label}' (the rule flags "
                    f"{p['min_drop']:.2f} or more), with {samples} and {usual_samples} samples "
                    f"(at least {p['min_samples']} each)."
                ),
            )
        )
    return out
