"""R2 gate: two real server processes on one PostgreSQL (review-1 F-017, known gap since B4).

The server is built for one process per database, but `--workers 2` or two replicas must not
break it. Until now the locks were proven by unit tests only. This starts two `python -m
llmops_server.serve` processes at the same moment against an EMPTY database and checks:

1. both come up: the migration ran once, behind its advisory lock, with no race;
2. events sent half to each process are all stored, and the same batch sent to both is stored once;
3. a background job (retention) does not run in either process while its lock is held elsewhere,
   and runs as soon as it is free;
4. job rounds in both processes (retention, insights, alerts every 1-2 s) log no failure;
5. after both stop, no advisory lock is left held.

Needs LLMOPS_DB_URL (a PostgreSQL URL; the CI job uses a service container) and `pip install -e
".[server]"`. Run: python scripts/ci_two_servers.py
"""

from __future__ import annotations

import os
import secrets
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
from ci_lib import check, summary
from sqlalchemy import create_engine, text

DB_URL = os.environ["LLMOPS_DB_URL"]
PORTS = (18765, 18766)
KEY = secrets.token_urlsafe(32)
AUTH = {"Authorization": f"Bearer {KEY}"}
RETENTION_LOCK = 7_450_002  # llmops_server.locks.RETENTION
SVC = f"two-{secrets.token_hex(3)}"
DAY = 86_400


def start_servers(workdir: Path) -> list[tuple[subprocess.Popen, Path]]:
    env = os.environ | {
        "LLMOPS_DB_URL": DB_URL,
        "LLMOPS_API_KEY": KEY,
        "LLMOPS_BEACON_KEY": secrets.token_urlsafe(24),
        "LLMOPS_LOKI_URL": "",
        "LLMOPS_RETENTION_INTERVAL_S": "1",
        "LLMOPS_INSIGHTS_INTERVAL_S": "2",
        "LLMOPS_NOTIFY_INTERVAL_S": "2",
    }
    procs = []
    for port in PORTS:  # back to back, so both race for the empty database
        out = workdir / f"server-{port}.log"
        cmd = [sys.executable, "-m", "llmops_server.serve", "--port", str(port)]
        with out.open("wb") as handle:  # the child keeps its own copy of the handle
            proc = subprocess.Popen(cmd, env=env, cwd=workdir, stdout=handle, stderr=handle)
        procs.append((proc, out))
    return procs


def url(i: int, path: str) -> str:
    return f"http://127.0.0.1:{PORTS[i]}{path}"


def post(i: int, events: list[dict], batch_id: str | None = None) -> None:
    headers = AUTH | ({"X-LLMOps-Batch": batch_id} if batch_id else {})
    r = httpx.post(url(i, "/v1/ingest"), json=events, headers=headers, timeout=10)
    assert r.status_code == 202, f"server {i} answered {r.status_code}: {r.text[:200]}"


def scalar(engine, sql: str, **params) -> int:
    with engine.connect() as conn:
        return int(conn.execute(text(sql), params).scalar() or 0)


def expect(engine, sql: str, want: int, **params):
    def run() -> str | None:
        n = scalar(engine, sql, **params)
        return None if n == want else f"{sql} -> {n}, want {want}"

    return run


def task(i: int) -> dict:
    return {"service": SVC, "env": "ci", "type": "task", "ts": time.time() + i / 1000,
            "task": f"t{i}", "state": "success"}  # fmt: skip


def span(span_id: str, start_ts: float) -> dict:
    return {"service": SVC, "env": "ci", "type": "span", "trace_id": secrets.token_hex(16),
            "span_id": span_id, "parent_id": None, "name": "ci-old-span", "kind": "internal",
            "start_ts": start_ts, "duration_ms": 3.0, "status": "ok", "attrs": {}}  # fmt: skip


def llm(trace: str, span_id: str) -> dict:
    return {"service": SVC, "env": "ci", "type": "llm", "ts": time.time(), "trace_id": trace,
            "span_id": span_id, "provider": "ci", "model": "ci-model", "input_tokens": 3,
            "output_tokens": 4, "cost_usd": 0.0, "latency_ms": 5.0, "streaming": False}  # fmt: skip


def run(engine, procs) -> None:
    def both_up() -> str | None:
        for i, (proc, log) in enumerate(procs):
            if proc.poll() is not None:
                return f"server {i} exited with {proc.returncode}: {log.read_text()[-2000:]}"
            if httpx.get(url(i, "/healthz"), timeout=5).status_code != 200:
                return f"server {i} is not healthy yet"
        return None

    check("two servers: both start on one empty database", both_up)
    check(
        "two servers: the schema was migrated once",
        expect(engine, "SELECT count(*) FROM alembic_version", 1),
    )

    n = 100
    for i in range(0, n, 10):
        post(i // 10 % 2, [task(j) for j in range(i, i + 10)])
    check(
        "two servers: events sent to both are all stored",
        expect(engine, "SELECT count(*) FROM tasks WHERE service = :s", n, s=SVC),
    )

    trace, sid = secrets.token_hex(16), secrets.token_hex(8)
    batch, same = secrets.token_hex(16), [llm(trace, sid)]
    post(0, same, batch)
    post(1, same, batch)  # the other process has never seen this batch id
    check(
        "two servers: the same batch sent to both is stored once",
        expect(engine, "SELECT count(*) FROM llm_calls WHERE trace_id = :t", 1, t=trace),
    )

    old = secrets.token_hex(8)
    old_rows = "SELECT count(*) FROM spans WHERE service = :s AND span_id = :i"
    holder = engine.connect()
    holder.execute(text("SELECT pg_advisory_lock(:k)"), {"k": RETENTION_LOCK})
    holder.commit()
    try:
        post(0, [span(old, time.time() - 30 * DAY)])  # older than the 7-day span retention
        check("two servers: an expired span is stored", expect(engine, old_rows, 1, s=SVC, i=old))
        time.sleep(6)  # about five retention rounds in each process
        check(
            "two servers: no process runs retention while its lock is held elsewhere",
            expect(engine, old_rows, 1, s=SVC, i=old),
        )
    finally:
        holder.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": RETENTION_LOCK})
        holder.close()
    check(
        "two servers: retention runs once the lock is free",
        expect(engine, old_rows, 0, s=SVC, i=old),
    )

    def no_failures() -> str | None:
        for i, (_, log) in enumerate(procs):
            text_ = log.read_text(errors="replace")
            for bad in ("Traceback", "failed: ", "dropping", "dropped"):
                if bad in text_:
                    return f"server {i} logged {bad!r}: {text_[-2000:]}"
        return None

    check("two servers: job rounds in both processes log no failure", no_failures)


def stop(procs) -> None:
    for proc, _ in procs:
        if proc.poll() is None:
            proc.terminate()
    for proc, _ in procs:
        try:
            proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            proc.kill()


def main() -> None:
    engine = create_engine(DB_URL, pool_pre_ping=True)
    with tempfile.TemporaryDirectory() as tmp:
        procs = start_servers(Path(tmp))
        try:
            run(engine, procs)
        finally:
            stop(procs)
            for i, (_, log) in enumerate(procs):
                print(f"\n--- server {i} log (last lines) ---\n{log.read_text()[-1500:]}")
        check(
            "two servers: no advisory lock left held after both stop",
            expect(engine, "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory'", 0),
        )
    engine.dispose()
    summary()


if __name__ == "__main__":
    main()
