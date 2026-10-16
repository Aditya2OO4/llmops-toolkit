"""Phase 1 checks: services healthy, server up, Prometheus target, Grafana datasources."""

from __future__ import annotations

import subprocess
from collections.abc import Callable

import httpx
from ci_lib import COMPOSE, GRAFANA, GRAFANA_AUTH, PROM, SERVER, check


def service_healthy(service: str) -> Callable[[], str | None]:
    def run() -> str | None:
        cid = subprocess.run(
            [*COMPOSE, "ps", "-q", service], capture_output=True, text=True, check=True
        ).stdout.strip()
        if not cid:
            return f"{service}: no container"
        status = subprocess.run(
            ["docker", "inspect", "-f", "{{.State.Health.Status}}", cid],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        return None if status == "healthy" else f"{service} health={status}"

    return run


def healthz() -> str | None:
    r = httpx.get(f"{SERVER}/healthz", timeout=5)
    return None if r.status_code == 200 else f"status {r.status_code}"


def metrics_up() -> str | None:
    r = httpx.get(f"{SERVER}/metrics", timeout=5)
    return None if "llmops_server_up 1.0" in r.text else "llmops_server_up missing"


def prom_target_up() -> str | None:
    data = httpx.get(f"{PROM}/api/v1/targets", timeout=5).json()
    for t in data["data"]["activeTargets"]:
        if t["labels"].get("job") == "llmops-server":
            return None if t["health"] == "up" else f"target health={t['health']}"
    return "llmops-server target not found"


def datasource_ok(uid: str) -> Callable[[], str | None]:
    def run() -> str | None:
        r = httpx.get(f"{GRAFANA}/api/datasources/uid/{uid}/health", auth=GRAFANA_AUTH, timeout=10)
        body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        ok = r.status_code == 200 and str(body.get("status", "")).upper() == "OK"
        return None if ok else f"status {r.status_code} body {r.text[:200]}"

    return run


def run() -> None:
    for svc in ("postgres", "loki", "prometheus", "grafana", "llmops-server"):
        check(f"{svc} healthy", service_healthy(svc))
    check("llmops-server /healthz", healthz)
    check("llmops-server /metrics", metrics_up)
    check("prometheus target UP", prom_target_up)
    for uid in ("prometheus", "loki", "postgres"):
        check(f"grafana datasource {uid}", datasource_ok(uid))
