"""Shared helpers for the stack acceptance checks (pure Python + httpx)."""

from __future__ import annotations

import os
import sys
import time
from collections.abc import Callable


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
LOKI = os.getenv("LOKI_URL", f"http://127.0.0.1:{os.getenv('LLMOPS_LOKI_PORT', '3100')}")
API_KEY = os.getenv("LLMOPS_API_KEY", "")
GRAFANA_AUTH = ("admin", os.getenv("LLMOPS_GRAFANA_ADMIN_PASSWORD", "admin"))
COMPOSE = [
    "docker",
    "compose",
    "--env-file",
    ".env",
    "-f",
    "docker/docker-compose.yml",
    "--profile",
    "demo",
]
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
    print(f"\n{'CHECK':<46}RESULT")
    for name, res in results:
        print(f"{name:<46}{res}")
