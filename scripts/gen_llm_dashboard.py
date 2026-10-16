"""LLM dashboard definition (imported by gen_dashboards.py). PromQL + three PostgreSQL panels."""

from __future__ import annotations

from typing import Any

from gen_dashboards import RI, SEL, dashboard, panel, target, trace_links

PG = {"type": "grafana-postgresql-datasource", "uid": "postgres"}
_WHERE = "$__timeFilter(ts) AND service = '$service' AND env = '$env'"

TTFT_SQL = (
    "SELECT $__timeGroupAlias(ts, $__interval), model AS metric, avg(ttft_ms) AS ttft_ms "
    f"FROM llm_calls WHERE {_WHERE} AND ttft_ms IS NOT NULL GROUP BY 1, 2 ORDER BY 1"
)
BY_VERSION_SQL = (
    "SELECT COALESCE(prompt_version, '(none)') AS prompt_version, count(*) AS calls, "
    "sum(cost_usd) AS cost_usd, avg(latency_ms) AS avg_latency_ms, "
    "sum(CASE WHEN error IS NULL THEN 0 ELSE 1 END) AS errors "
    f"FROM llm_calls WHERE {_WHERE} GROUP BY 1 ORDER BY 2 DESC"
)
RECENT_SQL = (
    'SELECT ts AS "time", model, prompt_version, input_tokens AS "in", output_tokens AS "out", '
    "round(cost_usd::numeric, 6) AS cost_usd, round(latency_ms::numeric) AS latency_ms, "
    "round(ttft_ms::numeric) AS ttft_ms, error, trace_id "
    f"FROM llm_calls WHERE {_WHERE} ORDER BY ts DESC LIMIT 50"
)


def pg_target(sql: str, fmt: str) -> dict[str, Any]:
    return {
        "refId": "A",
        "datasource": PG,
        "format": fmt,
        "rawQuery": True,
        "editorMode": "code",
        "rawSql": sql,
    }


def llm() -> dict[str, Any]:
    req = f"llm_requests_total{{{SEL}}}"
    lat = f"llm_latency_seconds_bucket{{{SEL}}}"
    return dashboard(
        "llmops-llm",
        "LLMOps / LLM",
        [
            panel(
                "stat", "LLM requests / hour", [target(f"sum(increase({req}[1h]))")], (0, 0, 4, 4)
            ),
            panel(
                "stat",
                "Cost / hour",
                [target(f"sum(increase(llm_cost_usd_total{{{SEL}}}[1h]))")],
                (4, 0, 4, 4),
                "currencyUSD",
            ),
            panel(
                "stat",
                "Cost / request",
                [
                    target(
                        f"sum(increase(llm_cost_usd_total{{{SEL}}}[1h])) / sum(increase({req}[1h]))"
                    )
                ],
                (8, 0, 4, 4),
                "currencyUSD",
            ),
            panel(
                "stat",
                "Tokens / hour",
                [target(f"sum(increase(llm_tokens_total{{{SEL}}}[1h]))")],
                (12, 0, 4, 4),
            ),
            panel(
                "stat",
                "Error rate",
                [
                    target(
                        f'sum(rate(llm_requests_total{{{SEL},status="error"}}[{RI}])) / sum(rate({req}[{RI}]))'
                    )
                ],
                (16, 0, 4, 4),
                "percentunit",
            ),
            panel(
                "stat",
                "p95 latency",
                [target(f"histogram_quantile(0.95, sum by (le) (rate({lat}[{RI}])))")],
                (20, 0, 4, 4),
                "s",
            ),
            panel(
                "timeseries",
                "Tokens / min (input vs output)",
                [
                    target(
                        f"sum by (direction) (rate(llm_tokens_total{{{SEL}}}[{RI}])) * 60",
                        "{{direction}}",
                    )
                ],
                (0, 4, 12, 8),
            ),
            panel(
                "timeseries",
                "Cost / hour by model",
                [
                    target(
                        f"sum by (model) (rate(llm_cost_usd_total{{{SEL}}}[{RI}])) * 3600",
                        "{{model}}",
                    )
                ],
                (12, 4, 12, 8),
                "currencyUSD",
            ),
            panel(
                "timeseries",
                "Latency p50 / p95 by model",
                [
                    target(
                        f"histogram_quantile({q}, sum by (le, model) (rate({lat}[{RI}])))",
                        f"p{int(q * 100)} {{{{model}}}}",
                        ref,
                    )
                    for q, ref in ((0.5, "A"), (0.95, "B"))
                ],
                (0, 12, 12, 8),
                "s",
            ),
            panel(
                "timeseries",
                "Errors / min by type",
                [
                    target(
                        f"sum by (error_type) (rate(llm_errors_total{{{SEL}}}[{RI}])) * 60",
                        "{{error_type}}",
                    )
                ],
                (12, 12, 12, 8),
                description="rate_limit, timeout, bad_json, other",
            ),
            panel(
                "timeseries",
                "Time to first token (streaming, avg ms)",
                [pg_target(TTFT_SQL, "time_series")],
                (0, 20, 12, 8),
                "ms",
                ds=PG,
                description="From PostgreSQL llm_calls: TTFT is not a Prometheus metric.",
            ),
            panel(
                "table",
                "By prompt version",
                [pg_target(BY_VERSION_SQL, "table")],
                (12, 20, 12, 8),
                ds=PG,
            ),
            trace_links(
                panel(
                    "table",
                    "Recent LLM calls",
                    [pg_target(RECENT_SQL, "table")],
                    (0, 28, 24, 10),
                    ds=PG,
                    description="Click a trace_id to open the trace page.",
                )
            ),
        ],
    )
