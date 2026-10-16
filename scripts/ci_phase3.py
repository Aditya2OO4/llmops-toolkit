"""Phase 3 checks: SDK demo events reach Postgres; a dead server never crashes the app."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time

from ci_lib import API_KEY, SERVER, check
from ci_phase2 import psql_count, rows_exist


def run_demo(url: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "LLMOPS_URL": url, "LLMOPS_API_KEY": API_KEY}
    return subprocess.run(
        [sys.executable, "examples/demo_app/sdk_demo.py"],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


def run() -> None:
    proc = run_demo(SERVER)
    trace = json.loads(proc.stdout.strip().splitlines()[-1])["trace_id"] if proc.stdout else ""

    def demo_ok() -> str | None:
        return (
            None
            if proc.returncode == 0 and trace
            else f"exit {proc.returncode}: {proc.stderr[-300:]}"
        )

    check("sdk demo exits 0", demo_ok)
    check("sdk spans in postgres", rows_exist("spans", f"trace_id='{trace}'"))

    def linked() -> str | None:
        n = psql_count(
            f"SELECT count(*) FROM spans WHERE trace_id='{trace}' AND parent_id IS NOT NULL"
        )
        return None if n == 3 else f"expected 3 child spans, got {n}"

    check("sdk spans share trace, 3 children", linked)

    def survives_dead_server() -> str | None:
        t0 = time.monotonic()
        dead = run_demo("http://127.0.0.1:1")
        took = time.monotonic() - t0
        if dead.returncode != 0:
            return f"app crashed with server down (exit {dead.returncode}): {dead.stderr[-300:]}"
        return None if took < 15 else f"app blocked for {took:.1f}s with server down"

    check("sdk app survives server down", survives_dead_server)
