"""Phase 11 checks (stack job): GET /v1/services, `llmops doctor` (good and wrong key) and
`llmops init` against the running stack. The clean-checkout `up -> demo -> doctor` path runs in
the separate `cli` job (scripts/ci_cli_check.py)."""

from __future__ import annotations

import os
import subprocess
import sys

import httpx
from ci_lib import API_KEY, SERVER, check
from ci_phase4 import SERVICE


def _cli(*args: str, **env: str) -> subprocess.CompletedProcess:
    cmd = [sys.executable, "-m", "llmops_cli.main", *args]
    full_env = {**os.environ, "LLMOPS_URL": SERVER, "LLMOPS_API_KEY": API_KEY, **env}
    return subprocess.run(cmd, env=full_env, capture_output=True, text=True, timeout=60)


def _expect(proc: subprocess.CompletedProcess, code: int, *markers: str):
    def fn() -> str | None:
        if proc.returncode != code:
            return f"exit {proc.returncode}, expected {code}: {proc.stdout[-500:]}"
        missing = [m for m in markers if m not in proc.stdout]
        return f"not in output: {missing}" if missing else None

    return fn


def _services() -> str | None:
    if httpx.get(f"{SERVER}/v1/services", timeout=5).status_code != 401:
        return "GET /v1/services without a key must be 401"
    r = httpx.get(
        f"{SERVER}/v1/services", headers={"Authorization": f"Bearer {API_KEY}"}, timeout=5
    )
    names = {row["service"] for row in r.json().get("services", [])}
    return None if SERVICE in names else f"'{SERVICE}' not in {sorted(names)}"


def run() -> None:
    check("GET /v1/services lists the demo service", _services)
    ok = _cli("doctor", "--service", SERVICE)
    print(ok.stdout)
    check("llmops doctor exits 0", _expect(ok, 0, "all good", f"{SERVICE} / ci"))
    bad = _cli("doctor", LLMOPS_API_KEY="wrong-key")
    check("llmops doctor wrong key exits 1", _expect(bad, 1, "401"))
    init = _cli("init", "examples/demo_app", "--service", "shop")
    check(
        "llmops init detects fastapi + celery",
        _expect(init, 0, "detected: fastapi, celery", "lo.instrument_fastapi(app)"),
    )
