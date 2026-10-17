"""Generate Grafana dashboard JSON into docker/grafana/dashboards/. Run: python scripts/gen_dashboards.py

The JSON is committed (Grafana provisions it as code); this generator keeps it consistent.
Every panel is driven by the `service` and `env` dropdowns.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

OUT = Path(__file__).resolve().parent.parent / "docker" / "grafana" / "dashboards"
PROM = {"type": "prometheus", "uid": "prometheus"}
LOKI = {"type": "loki", "uid": "loki"}
SEL = 'service="$service",env="$env"'
RI = "$__rate_interval"
TRACE_UI = os.getenv("LLMOPS_TRACE_UI_URL", "http://127.0.0.1:8765")  # as the browser sees it
_NAMES = "http_requests_total|llm_requests_total|celery_task_total|llmops_eval_score"


def target(expr: str, legend: str = "", ref: str = "A", ds: dict | None = None) -> dict[str, Any]:
    t: dict[str, Any] = {
        "refId": ref,
        "expr": expr,
        "legendFormat": legend,
        "datasource": ds or PROM,
    }
    return t


def panel(
    kind: str,
    title: str,
    targets: list[dict],
    pos: tuple[int, int, int, int],
    unit: str = "",
    ds: dict | None = None,
    description: str = "",
) -> dict[str, Any]:
    x, y, w, h = pos
    p: dict[str, Any] = {
        "type": kind,
        "title": title,
        "description": description,
        "datasource": ds or PROM,
        "gridPos": {"x": x, "y": y, "w": w, "h": h},
        "targets": targets,
        "fieldConfig": {"defaults": {"unit": unit}, "overrides": []},
        "options": {},
    }
    if kind == "timeseries":
        p["options"] = {"legend": {"displayMode": "list", "placement": "bottom"}}
    if kind == "logs":
        p["options"] = {"showTime": True, "wrapLogMessage": True, "sortOrder": "Descending"}
    return p


def variable(name: str, query: str, label: str) -> dict[str, Any]:
    return {
        "name": name,
        "label": label,
        "type": "query",
        "datasource": PROM,
        "definition": query,
        "query": {"qryType": 1, "query": query, "refId": f"var-{name}"},
        "refresh": 2,
        "sort": 1,
        "includeAll": False,
        "multi": False,
    }


def dashboard(uid: str, title: str, panels: list[dict]) -> dict[str, Any]:
    for i, p in enumerate(panels, start=1):
        p["id"] = i
    return {
        "uid": uid,
        "title": title,
        "tags": ["llmops"],
        "timezone": "browser",
        "schemaVersion": 39,
        "version": 1,
        "refresh": "10s",
        "time": {"from": "now-1h", "to": "now"},
        "templating": {
            "list": [
                {
                    "name": "traceui",
                    "type": "constant",
                    "hide": 2,
                    "query": TRACE_UI,
                    "current": {"text": TRACE_UI, "value": TRACE_UI},
                },
                variable("service", f'label_values({{__name__=~"{_NAMES}"}}, service)', "Service"),
                variable(
                    "env",
                    f'label_values({{__name__=~"{_NAMES}",service="$service"}}, env)',
                    "Env",
                ),
            ]
        },
        "panels": panels,
    }


def trace_links(p: dict[str, Any], field: str = "trace_id") -> dict[str, Any]:
    """Make the `trace_id` column of a table panel link to the trace page."""
    link = {
        "title": "Open trace",
        "url": "${traceui}/ui/traces/${__value.raw}",
        "targetBlank": True,
    }
    p["fieldConfig"]["overrides"].append(
        {
            "matcher": {"id": "byName", "options": field},
            "properties": [{"id": "links", "value": [link]}],
        }
    )
    return p


def overview() -> dict[str, Any]:
    req = f"http_requests_total{{{SEL}}}"
    return dashboard(
        "llmops-overview",
        "LLMOps / Overview",
        [
            panel(
                "stat", "Request rate", [target(f"sum(rate({req}[{RI}]))")], (0, 0, 4, 4), "reqps"
            ),
            panel(
                "stat",
                "Error rate (5xx)",
                [
                    target(
                        f'sum(rate(http_requests_total{{{SEL},status_class="5xx"}}[{RI}])) / sum(rate({req}[{RI}]))'
                    )
                ],
                (4, 0, 4, 4),
                "percentunit",
            ),
            panel(
                "stat",
                "p95 latency",
                [
                    target(
                        f"histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket{{{SEL}}}[{RI}])))"
                    )
                ],
                (8, 0, 4, 4),
                "s",
            ),
            panel(
                "stat",
                "LLM cost / hour",
                [target(f"sum(increase(llm_cost_usd_total{{{SEL}}}[1h]))")],
                (12, 0, 4, 4),
                "currencyUSD",
            ),
            panel(
                "stat",
                "Latest eval score",
                [target(f'avg(llmops_eval_score{{{SEL},mode="offline"}})')],
                (16, 0, 4, 4),
                "percentunit",
            ),
            panel(
                "timeseries",
                "Requests / s by status class",
                [target(f"sum by (status_class) (rate({req}[{RI}]))", "{{status_class}}")],
                (0, 4, 12, 8),
                "reqps",
            ),
            panel(
                "timeseries",
                "p50 / p95 / p99 latency",
                [
                    target(
                        f"histogram_quantile({q}, sum by (le) (rate(http_request_duration_seconds_bucket{{{SEL}}}[{RI}])))",
                        f"p{int(q * 100)}",
                        ref,
                    )
                    for q, ref in ((0.5, "A"), (0.95, "B"), (0.99, "C"))
                ],
                (12, 4, 12, 8),
                "s",
            ),
            panel(
                "logs",
                "Recent logs",
                [target('{service="$service",env="$env"}', ds=LOKI)],
                (0, 12, 24, 10),
                ds=LOKI,
                description="Each line carries trace_id. Trace page link arrives in Phase 7.",
            ),
        ],
    )


def main() -> None:
    from gen_backend_dashboard import backend
    from gen_evals_dashboard import evals
    from gen_llm_dashboard import llm
    from gen_traces_dashboard import traces

    OUT.mkdir(parents=True, exist_ok=True)
    dashboards = (("overview", overview()), ("backend", backend()), ("llm", llm()))
    for name, dash in (*dashboards, ("traces", traces()), ("evals", evals())):
        (OUT / f"{name}.json").write_text(json.dumps(dash, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {OUT / (name + '.json')}")


if __name__ == "__main__":
    main()
