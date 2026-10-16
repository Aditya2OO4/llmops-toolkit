"""Logs & Traces dashboard (imported by gen_dashboards.py): slow requests, error spans, logs.

Every trace_id cell links to the trace page; log lines link through the Loki derived field.
"""

from __future__ import annotations

from typing import Any

from gen_dashboards import dashboard, panel, trace_links
from gen_llm_dashboard import PG, pg_target

LOKI = {"type": "loki", "uid": "loki"}
_WHERE = "$__timeFilter(start_ts) AND service = '$service' AND env = '$env'"

SLOW_SQL = (
    'SELECT start_ts AS "time", name, round(duration_ms::numeric, 1) AS duration_ms, status, '
    f"trace_id FROM spans WHERE {_WHERE} AND kind = 'http_server' "
    "ORDER BY duration_ms DESC LIMIT 25"
)
ERRORS_SQL = (
    'SELECT start_ts AS "time", name, kind, round(duration_ms::numeric, 1) AS duration_ms, '
    "attrs->>'error.type' AS error_type, trace_id "
    f"FROM spans WHERE {_WHERE} AND status = 'error' ORDER BY start_ts DESC LIMIT 25"
)
HELP = (
    "Click a **trace_id** (tables) or **Open trace** (log line details) to see the span waterfall,"
    " the request's logs and its LLM calls. Direct link: `${traceui}/ui/traces/<trace_id>`."
)


def traces() -> dict[str, Any]:
    text = panel("text", "How to open a trace", [], (0, 0, 24, 3))
    text.pop("datasource")
    text["options"] = {"mode": "markdown", "content": HELP}
    return dashboard(
        "llmops-traces",
        "LLMOps / Logs & Traces",
        [
            text,
            trace_links(
                panel(
                    "table",
                    "Slowest requests",
                    [pg_target(SLOW_SQL, "table")],
                    (0, 3, 12, 10),
                    ds=PG,
                )
            ),
            trace_links(
                panel(
                    "table",
                    "Recent error spans",
                    [pg_target(ERRORS_SQL, "table")],
                    (12, 3, 12, 10),
                    ds=PG,
                )
            ),
            panel(
                "logs",
                "Logs",
                [
                    {
                        "refId": "A",
                        "expr": '{service="$service",env="$env"}',
                        "datasource": LOKI,
                    }
                ],
                (0, 13, 24, 12),
                ds=LOKI,
                description="Expand a line and use 'Open trace' to jump to its trace page.",
            ),
        ],
    )
