"""Backend dashboard (imported by gen_dashboards.py): HTTP per route + Celery."""

from __future__ import annotations

from typing import Any

from gen_dashboards import RI, SEL, dashboard, panel, target


def backend() -> dict[str, Any]:
    req = f"http_requests_total{{{SEL}}}"
    dur = f"http_request_duration_seconds_bucket{{{SEL}}}"
    return dashboard(
        "llmops-backend",
        "LLMOps / Backend",
        [
            panel(
                "timeseries",
                "Request rate by route",
                [target(f"sum by (route) (rate({req}[{RI}]))", "{{route}}")],
                (0, 0, 12, 8),
                "reqps",
            ),
            panel(
                "timeseries",
                "p95 latency by route",
                [
                    target(
                        f"histogram_quantile(0.95, sum by (le, route) (rate({dur}[{RI}])))",
                        "{{route}}",
                    )
                ],
                (12, 0, 12, 8),
                "s",
            ),
            panel(
                "timeseries",
                "5xx rate by route",
                [
                    target(
                        f'sum by (route) (rate(http_requests_total{{{SEL},status_class="5xx"}}[{RI}]))',
                        "{{route}}",
                    )
                ],
                (0, 8, 12, 8),
                "reqps",
            ),
            panel(
                "timeseries",
                "Requests by method and status",
                [
                    target(
                        f"sum by (method, status_class) (rate({req}[{RI}]))",
                        "{{method}} {{status_class}}",
                    )
                ],
                (12, 8, 12, 8),
                "reqps",
            ),
            panel(
                "timeseries",
                "Celery task duration p95",
                [
                    target(
                        f"histogram_quantile(0.95, sum by (le, task) (rate(celery_task_duration_seconds_bucket{{{SEL}}}[{RI}])))",
                        "{{task}}",
                    )
                ],
                (0, 16, 8, 8),
                "s",
            ),
            panel(
                "timeseries",
                "Celery task failures",
                [
                    target(
                        f'sum by (task) (increase(celery_task_total{{{SEL},state="failure"}}[{RI}]))',
                        "{{task}}",
                    )
                ],
                (8, 16, 8, 8),
            ),
            panel(
                "timeseries",
                "Celery tasks by state",
                [
                    target(
                        f"sum by (task, state) (rate(celery_task_total{{{SEL}}}[{RI}]))",
                        "{{task}} {{state}}",
                    )
                ],
                (0, 24, 24, 8),
                "ops",
            ),
            panel(
                "timeseries",
                "Celery queue depth",
                [target(f"celery_queue_depth{{{SEL}}}", "{{queue}}")],
                (16, 16, 8, 8),
            ),
        ],
    )
