"""Load test: one real server on PostgreSQL, SDK-shaped traffic at rising rates, published numbers.

Each simulated app request is what the SDK sends for a FastAPI route that calls an LLM: a server
span, a database span, an LLM span, the `llm` event and one log line (5 events). Like real apps,
many senders each post one batch per second. Every stage runs at a fixed rate for STAGE_S seconds
with its own service name, then waits for the server's write queue to drain and counts the rows
that reached PostgreSQL. While a stage runs, the two heaviest screen calls (Overview's summary and
the slowest requests) are timed every 2 s.

Output: a Markdown table (stdout and $GITHUB_STEP_SUMMARY) and load-results.json. The run fails only
when an accepted event goes missing without the server counting a drop, or the server dies.

Needs LLMOPS_DB_URL (PostgreSQL) and `pip install -e ".[server]"`.
Run: python scripts/load_test.py [--rates 500,1000,2000,4000] [--seconds 60]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
from sqlalchemy import create_engine, text

DB_URL = os.environ["LLMOPS_DB_URL"]
PORT = 18780
BASE = f"http://127.0.0.1:{PORT}"
KEY = secrets.token_urlsafe(32)
AUTH = {"Authorization": f"Bearer {KEY}"}
EVENTS_PER_REQUEST = 5
BATCH_TARGET = 250  # events per POST; the SDK sends up to 500 once a second
ROUTES = ("/apply", "/search", "/items/{id}", "/chat", "/health")


def request_events(service: str, now: float) -> list[dict]:
    trace, root, db, llm = (secrets.token_hex(16), *(secrets.token_hex(8) for _ in range(3)))
    route = ROUTES[int(now * 1000) % len(ROUTES)]
    common = {"service": service, "env": "load", "trace_id": trace}
    span = {**common, "type": "span", "start_ts": now, "status": "ok"}
    http = {"http.route": route, "http.method": "POST", "http.status": 200}
    return [
        {**span, "span_id": root, "parent_id": None, "name": f"POST {route}",
         "kind": "http_server", "duration_ms": 420.0, "attrs": http},
        {**span, "span_id": db, "parent_id": root, "name": "SELECT jobs", "kind": "db",
         "duration_ms": 12.0, "attrs": {}},
        {**span, "span_id": llm, "parent_id": root, "name": "chat.completions", "kind": "llm",
         "duration_ms": 380.0, "attrs": {}},
        {**common, "type": "llm", "ts": now, "span_id": llm, "provider": "openai",
         "model": "gpt-4o-mini", "prompt_version": "v3", "input_tokens": 812, "output_tokens": 164,
         "cost_usd": 0.00022, "latency_ms": 380.0, "streaming": False},
        {**common, "type": "log", "ts": now, "span_id": root, "level": "INFO",
         "msg": f"handled POST {route}", "logger": "app", "fields": {}},
    ]  # fmt: skip


def pct(values: list[float], p: float) -> float:
    if not values:
        return float("nan")
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(p / 100 * (len(ordered) - 1))))]


def metric_sum(body: str, name: str) -> float:
    total = 0.0
    for line in body.splitlines():
        if line.startswith(name + "{") or line.startswith(name + " "):
            total += float(line.rsplit(" ", 1)[1])
    return total


def proc_stats(pid: int) -> tuple[float, float]:
    """(RSS in MB, CPU seconds used) from /proc; (nan, nan) where /proc does not exist."""
    try:
        rss = next(
            ln
            for ln in Path(f"/proc/{pid}/status").read_text().splitlines()
            if ln.startswith("VmRSS")
        )
        fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        cpu = (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")
        return int(rss.split()[1]) / 1024, cpu
    except (OSError, StopIteration, ValueError, AttributeError):
        return float("nan"), float("nan")


async def sender(
    client: httpx.AsyncClient, service: str, per_second: int, until: float, out: dict
) -> None:
    requests = max(1, per_second // EVENTS_PER_REQUEST)
    tick = time.monotonic() + secrets.randbelow(1000) / 1000  # senders do not all fire together
    while tick < until:
        await asyncio.sleep(max(0.0, tick - time.monotonic()))
        now = time.time()
        batch = [e for _ in range(requests) for e in request_events(service, now)]
        started = time.perf_counter()
        try:
            r = await client.post("/v1/ingest", json=batch, headers=AUTH)
            out["latency"].append((time.perf_counter() - started) * 1000)
            if r.status_code < 300:
                out["accepted"] += len(batch)
            else:
                out["errors"] += 1
        except httpx.HTTPError:
            out["errors"] += 1
        out["sent"] += len(batch)
        tick += 1.0


async def screen_timer(
    client: httpx.AsyncClient, service: str, until: float, out: list[float]
) -> None:
    paths = (f"/api/v1/apps/{service}/summary", f"/api/v1/apps/{service}/requests?tab=slowest")
    while time.monotonic() < until:
        for path in paths:
            started = time.perf_counter()
            try:
                await client.get(path, params={"range": "1h"})
                out.append((time.perf_counter() - started) * 1000)
            except httpx.HTTPError:
                pass
        await asyncio.sleep(2)


def stored_counts(engine, service: str) -> tuple[int, int]:
    with engine.connect() as conn:
        spans = conn.execute(
            text("SELECT count(*) FROM spans WHERE service = :s"), {"s": service}
        ).scalar_one()
        calls = conn.execute(
            text("SELECT count(*) FROM llm_calls WHERE service = :s"), {"s": service}
        ).scalar_one()
    return spans, calls


async def stage(rate: int, seconds: int, pid: int, engine) -> dict:
    service = f"load-{rate}-{secrets.token_hex(2)}"
    senders = max(1, -(-rate // BATCH_TARGET))
    out = {"latency": [], "sent": 0, "accepted": 0, "errors": 0}
    screen: list[float] = []
    limits = httpx.Limits(max_connections=senders + 4)
    rss0, cpu0 = proc_stats(pid)
    async with httpx.AsyncClient(base_url=BASE, timeout=30, limits=limits) as client:
        dropped0 = metric_sum((await client.get("/metrics")).text, "llmops_rows_dropped_total")
        until = time.monotonic() + seconds
        start = time.monotonic()
        await asyncio.gather(
            *(sender(client, service, rate // senders, until, out) for _ in range(senders)),
            screen_timer(client, service, until, screen),
        )
        elapsed = time.monotonic() - start
        _, cpu1 = proc_stats(pid)
        rss_peak, _ = proc_stats(pid)
        drain_started = time.monotonic()
        while time.monotonic() - drain_started < 120:
            body = (await client.get("/metrics")).text
            if metric_sum(body, "llmops_queue_depth") == 0:
                break
            await asyncio.sleep(0.5)
        drain_s = time.monotonic() - drain_started
        dropped = (
            metric_sum((await client.get("/metrics")).text, "llmops_rows_dropped_total") - dropped0
        )
    requests = out["accepted"] // EVENTS_PER_REQUEST
    # Queue depth reaches 0 when the writer takes the last batch, before it commits: count again
    # until everything is there or the counts stop moving, so an in-flight batch is not "missing".
    counts = (-1, -1)
    settle_started = time.monotonic()
    while time.monotonic() - settle_started < 30:
        latest = stored_counts(engine, service)
        if latest == counts or (latest[0] >= requests * 3 and latest[1] >= requests):
            break
        counts = latest
        await asyncio.sleep(1)
    spans, calls = latest
    return {
        "target_events_per_s": rate,
        "senders": senders,
        "sent_events": out["sent"],
        "accepted_events": out["accepted"],
        "accepted_per_s": round(out["accepted"] / seconds),
        "failed_posts": out["errors"],
        "ingest_ms_p50": round(pct(out["latency"], 50), 1),
        "ingest_ms_p95": round(pct(out["latency"], 95), 1),
        "ingest_ms_p99": round(pct(out["latency"], 99), 1),
        "drain_s": round(drain_s, 1),
        "spans_stored": spans,
        "spans_expected": requests * 3,
        "llm_calls_stored": calls,
        "llm_calls_expected": requests,
        "rows_dropped_total": dropped,
        "screen_ms_p50": round(pct(screen, 50), 1),
        "screen_ms_p95": round(pct(screen, 95), 1),
        "server_rss_mb": round(rss_peak, 1),
        "server_cpu_pct": round(100 * (cpu1 - cpu0) / elapsed, 1),
        "rss_before_mb": round(rss0, 1),
    }


COLUMNS = (
    ("events/s asked", lambda r: r["target_events_per_s"]),
    ("accepted/s", lambda r: r["accepted_per_s"]),
    ("ingest p50 / p95 / p99 ms", lambda r: f"{r['ingest_ms_p50']} / {r['ingest_ms_p95']} / "
                                            f"{r['ingest_ms_p99']}"),
    ("failed posts", lambda r: r["failed_posts"]),
    ("spans stored", lambda r: f"{r['spans_stored']} of {r['spans_expected']}"),
    ("LLM calls stored", lambda r: f"{r['llm_calls_stored']} of {r['llm_calls_expected']}"),
    ("backlog cleared in", lambda r: f"{r['drain_s']} s"),
    ("screens p50 / p95 ms", lambda r: f"{r['screen_ms_p50']} / {r['screen_ms_p95']}"),
    ("server CPU", lambda r: f"{r['server_cpu_pct']} %"),
    ("server memory", lambda r: f"{r['server_rss_mb']} MB"),
)  # fmt: skip


def table(rows: list[dict]) -> str:
    lines = ["| " + " | ".join(name for name, _ in COLUMNS) + " |", "|" + "---|" * len(COLUMNS)]
    lines += ["| " + " | ".join(str(cell(r)) for _, cell in COLUMNS) + " |" for r in rows]
    return "\n".join(lines)


def start_server(workdir: Path) -> tuple[subprocess.Popen, Path]:
    env = os.environ | {"LLMOPS_DB_URL": DB_URL, "LLMOPS_API_KEY": KEY, "LLMOPS_LOKI_URL": ""}
    log = workdir / "server.log"
    with log.open("wb") as handle:
        cmd = [sys.executable, "-m", "llmops_server.serve", "--port", str(PORT)]
        proc = subprocess.Popen(cmd, env=env, cwd=workdir, stdout=handle, stderr=handle)
    for _ in range(120):
        try:
            if httpx.get(f"{BASE}/healthz", timeout=1).status_code == 200:
                return proc, log
        except httpx.HTTPError:
            time.sleep(0.5)
    proc.kill()
    sys.exit(f"server did not start:\n{log.read_text(errors='replace')[-3000:]}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rates", default="500,1000,2000,4000")
    parser.add_argument("--seconds", type=int, default=60)
    args = parser.parse_args()
    rates = [int(r) for r in args.rates.split(",")]
    engine = create_engine(DB_URL)
    with tempfile.TemporaryDirectory() as tmp:
        proc, log = start_server(Path(tmp))
        rows, problems = [], []
        try:
            for rate in rates:
                row = asyncio.run(stage(rate, args.seconds, proc.pid, engine))
                rows.append(row)
                print(json.dumps(row), flush=True)
                missing = row["spans_expected"] - row["spans_stored"]
                if missing > 0 and row["rows_dropped_total"] == 0:
                    problems.append(
                        f"{rate}/s: {missing} accepted spans missing and no drop counted"
                    )
                if proc.poll() is not None:
                    problems.append(f"server exited during the {rate}/s stage")
                    break
        finally:
            proc.terminate()
            proc.wait(timeout=30)
            server_log = log.read_text(errors="replace")
    report = table(rows)
    print(report)
    Path("load-results.json").write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(f"## Load test ({args.seconds} s per stage)\n\n{report}\n")
    if problems:
        print("\n".join(problems), server_log[-3000:], sep="\n", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
