"""Evals dashboard (imported by gen_dashboards.py): score trend per evaluator and prompt_version,
pass rate, regressions between consecutive runs, worst cases (linked to their traces), runs.

Prometheus holds the latest offline run per (evaluator, prompt_version) and the online window;
the per-run history and the case-level tables come from PostgreSQL.
"""

from __future__ import annotations

from typing import Any

from gen_dashboards import SEL, dashboard, panel, target, trace_links
from gen_llm_dashboard import PG, pg_target

LEGEND = "{{evaluator}} @ {{prompt_version}} ({{mode}})"
_RUNS = "r.service = '$service' AND r.env = '$env'"

PER_RUN_SQL = (
    "SELECT r.run_id, r.prompt_version, r.git_sha, r.mode, r.started_at, s.evaluator, "
    "avg(s.value) AS mean, avg(CASE WHEN s.passed THEN 1.0 ELSE 0.0 END) AS pass_rate, "
    "count(*) AS n "
    f"FROM eval_runs r JOIN eval_scores s ON s.run_id = r.run_id WHERE {_RUNS} "
    "AND $__timeFilter(r.started_at) GROUP BY 1, 2, 3, 4, 5, 6"
)
TREND_SQL = (
    f"WITH per_run AS ({PER_RUN_SQL}) "
    "SELECT started_at AS \"time\", evaluator || ' @ ' || prompt_version AS metric, mean "
    "FROM per_run WHERE mode = 'offline' ORDER BY 1"
)
# Each evaluator's run mean versus the previous offline run of the same service/env.
REGRESSIONS_SQL = (
    f"WITH per_run AS ({PER_RUN_SQL}), ranked AS ("
    "SELECT *, lag(mean) OVER w AS prev_mean, lag(prompt_version) OVER w AS prev_version "
    "FROM per_run WHERE mode = 'offline' "
    "WINDOW w AS (PARTITION BY evaluator ORDER BY started_at)) "
    'SELECT started_at AS "time", evaluator, prev_version AS baseline_version, '
    "prompt_version, round(prev_mean::numeric, 3) AS baseline, round(mean::numeric, 3) AS score, "
    "round((mean - prev_mean)::numeric, 3) AS delta, run_id "
    "FROM ranked WHERE prev_mean - mean > $threshold ORDER BY started_at DESC, delta LIMIT 50"
)
REGRESSION_COUNT_SQL = (
    f"SELECT count(*) AS regressions FROM ({REGRESSIONS_SQL.replace(' LIMIT 50', '')}) AS x"
)
WORST_SQL = (
    'SELECT s.ts AS "time", r.prompt_version, s.evaluator, s.case_id, '
    "round(s.value::numeric, 3) AS value, s.reason, s.trace_id "
    f"FROM eval_scores s JOIN eval_runs r ON r.run_id = s.run_id WHERE {_RUNS} "
    "AND $__timeFilter(s.ts) AND NOT s.passed ORDER BY s.value, s.ts DESC LIMIT 50"
)
RUNS_SQL = (
    f"WITH per_run AS ({PER_RUN_SQL}) "
    'SELECT started_at AS "time", run_id, prompt_version, mode, left(git_sha, 12) AS git_sha, '
    "max(n) AS cases, round(avg(mean)::numeric, 3) AS mean_score, "
    "round(avg(pass_rate)::numeric, 3) AS pass_rate "
    "FROM per_run GROUP BY 1, 2, 3, 4, 5 ORDER BY 1 DESC LIMIT 50"
)
RUN_COUNT_SQL = (
    f"SELECT count(*) AS runs FROM eval_runs r WHERE {_RUNS} AND $__timeFilter(r.started_at)"
)

THRESHOLD = {
    "name": "threshold",
    "label": "Regression threshold",
    "type": "textbox",
    "query": "0.05",
    "current": {"text": "0.05", "value": "0.05"},
}


def _pg(kind: str, title: str, sql: str, fmt: str, pos: tuple, unit: str = "", **kw) -> dict:
    return panel(kind, title, [pg_target(sql, fmt)], pos, unit, ds=PG, **kw)


def evals() -> dict[str, Any]:
    score = f"llmops_eval_score{{{SEL}}}"
    dash = dashboard(
        "llmops-evals",
        "LLMOps / Evals",
        [
            panel(
                "stat",
                "Latest offline score (mean)",
                [target(f'avg(llmops_eval_score{{{SEL},mode="offline"}})')],
                (0, 0, 6, 4),
                "percentunit",
            ),
            panel(
                "stat",
                "Pass rate (mean)",
                [target(f'avg(llmops_eval_pass_rate{{{SEL},mode="offline"}})')],
                (6, 0, 6, 4),
                "percentunit",
            ),
            _pg("stat", "Eval runs", RUN_COUNT_SQL, "table", (12, 0, 6, 4)),
            _pg(
                "stat",
                "Regressions",
                REGRESSION_COUNT_SQL,
                "table",
                (18, 0, 6, 4),
                description="Evaluator means that dropped more than $threshold vs the previous run.",
            ),
            panel(
                "timeseries",
                "Score per evaluator and prompt_version",
                [target(score, LEGEND)],
                (0, 4, 12, 9),
                "percentunit",
                description="Offline: mean of the latest run per prompt_version. Online: 15 min window.",
            ),
            panel(
                "timeseries",
                "Pass rate per evaluator and prompt_version",
                [target(f"llmops_eval_pass_rate{{{SEL}}}", LEGEND)],
                (12, 4, 12, 9),
                "percentunit",
            ),
            _pg(
                "timeseries",
                "Score trend per run (offline)",
                TREND_SQL,
                "time_series",
                (0, 13, 24, 9),
                "percentunit",
                description="One point per run: mean score per evaluator @ prompt_version.",
            ),
            _pg(
                "table",
                "Regressions vs previous run",
                REGRESSIONS_SQL,
                "table",
                (0, 22, 24, 8),
                description="Consecutive offline runs of this service/env, per evaluator.",
            ),
            trace_links(
                _pg(
                    "table",
                    "Worst cases (failed scores)",
                    WORST_SQL,
                    "table",
                    (0, 30, 24, 10),
                    description="Click a trace_id for the case's spans, LLM and judge calls.",
                )
            ),
            _pg("table", "Runs", RUNS_SQL, "table", (0, 40, 24, 8)),
        ],
    )
    dash["templating"]["list"].append(THRESHOLD)
    for p in dash["panels"]:
        if p["type"] == "timeseries":
            p["fieldConfig"]["defaults"]["min"] = 0
            p["fieldConfig"]["defaults"]["max"] = 1
    return dash
