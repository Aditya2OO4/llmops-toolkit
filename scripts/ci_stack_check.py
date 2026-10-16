"""Stack acceptance checks. Pure Python + httpx. Each phase adds its checks, grouped by phase."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from collections.abc import Callable

import httpx


def _load_dotenv(path: str = ".env") -> None:
    """Minimal .env reader so the script sees the same values compose does."""
    try:
        lines = open(path, encoding="utf-8").read().splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, val = line.partition("=")
            os.environ.setdefault(key.strip(), val.strip())


_load_dotenv()

SERVER = os.getenv(
    "LLMOPS_SERVER_URL", f"http://127.0.0.1:{os.getenv('LLMOPS_SERVER_PORT', '8765')}"
)
PROM = os.getenv(
    "PROMETHEUS_URL", f"http://127.0.0.1:{os.getenv('LLMOPS_PROMETHEUS_PORT', '9090')}"
)
GRAFANA = os.getenv("GRAFANA_URL", f"http://127.0.0.1:{os.getenv('LLMOPS_GRAFANA_PORT', '3000')}")
GRAFANA_AUTH = ("admin", os.getenv("LLMOPS_GRAFANA_ADMIN_PASSWORD", "admin"))
COMPOSE = ["docker", "compose", "--env-file", ".env", "-f", "docker/docker-compose.yml"]
TIMEOUT_S = float(os.getenv("CHECK_TIMEOUT_S", "120"))

results: list[tuple[str, str]] = []


def retry(fn: Callable[[], str | None]) -> None:
    """Call fn until it returns None (success) or the timeout passes (raise last message)."""
    deadline = time.monotonic() + TIMEOUT_S
    last = "no attempt"
    while time.monotonic() < deadline:
        try:
            msg = fn()
        except Exception as exc:  # noqa: BLE001
            msg = f"{type(exc).__name__}: {exc}"
        if msg is None:
            return
        last = msg
        time.sleep(2)
    raise AssertionError(last)


def check(name: str, fn: Callable[[], str | None]) -> None:
    try:
        retry(fn)
    except AssertionError as exc:
        results.append((name, "FAIL"))
        summary()
        print(f"\nFAILED: {name}: {exc}")
        sys.exit(1)
    results.append((name, "OK"))


def summary() -> None:
    print(f"\n{'CHECK':<34}RESULT")
    for name, res in results:
        print(f"{name:<34}{res}")


# ---- Phase 1 -------------------------------------------------------------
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


def main() -> None:
    for svc in ("postgres", "loki", "prometheus", "grafana", "llmops-server"):
        check(f"{svc} healthy", service_healthy(svc))
    check("llmops-server /healthz", healthz)
    check("llmops-server /metrics", metrics_up)
    check("prometheus target UP", prom_target_up)
    for uid in ("prometheus", "loki", "postgres"):
        check(f"grafana datasource {uid}", datasource_ok(uid))
    summary()


if __name__ == "__main__":
    main()
