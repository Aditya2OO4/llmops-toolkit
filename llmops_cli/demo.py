"""`llmops demo`: fill every dashboard with sample data.

Makes sure the stack runs with the demo profile (fake LLM, Redis, Celery worker), starts the
example FastAPI app with online eval on, sends mixed traffic (requests, errors, LLM calls,
streams, Celery tasks), then runs the example eval with prompt v1 and the degraded bad-v1 (the
gate must catch it).
Needs the llmops-toolkit checkout (examples/ and evals/).
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import typer

from llmops_cli import stack

DATASET = Path("evals/example/research_assistant.yaml")
APP = "examples.demo_app.app:app"
APP_FILE = Path("examples/demo_app/app.py")
NEEDS_CHECKOUT = (
    "`llmops demo` runs the example app from the llmops-toolkit checkout (git clone the repository "
    "and run it there). Installed with pip? Run `llmops server` and point your own app at it."
)
APP_LOG = Path(".llmops/demo-app.log")
DASHBOARDS = ("overview", "backend", "llm", "traces", "evals")
EXIT_REGRESSION = 3


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def demo_env(u: dict[str, str]) -> dict[str, str]:
    return {
        **os.environ,
        "LLMOPS_URL": os.getenv("LLMOPS_URL") or u["server"],
        "LLMOPS_ENV": os.getenv("LLMOPS_ENV", "local"),
        "LLMOPS_DEMO_LLM_BASE_URL": u["fake_llm"],
        "LLMOPS_DEMO_REDIS_URL": u["redis"],
        # score every live LLM call of the demo app (online eval, judge = fake LLM)
        "LLMOPS_ONLINE_EVAL_SAMPLE": os.getenv("LLMOPS_ONLINE_EVAL_SAMPLE", "1.0"),
        "LLMOPS_JUDGE_PROVIDER": "fake",
        "LLMOPS_JUDGE_MODEL": "fake-judge",
        "LLMOPS_JUDGE_BASE_URL": u["fake_llm"],
    }


def plan(rounds: int) -> list[tuple[str, int]]:
    """(path, expected status) for each request; deterministic mix."""
    reqs: list[tuple[str, int]] = []
    for i in range(1, rounds + 1):
        reqs.append((f"/items/{i}", 200))
        if i % 2:
            reqs.append((f"/llm?prompt=demo+question+{i}", 200))
        if i % 4 == 0:
            reqs.append(("/llm?stream=true", 200))
        if i % 3 == 0:
            reqs.append((f"/enqueue/{i}", 200))
        if i % 5 == 0:
            reqs.append(("/error", 500))
        if i % 7 == 0:
            reqs.append(("/slow", 200))
    reqs.append(("/llm?prompt=[429]+busy", 502))
    return reqs


def _wait_ready(base: str, proc: subprocess.Popen, timeout: float = 30) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and proc.poll() is None:
        try:
            if httpx.get(f"{base}/healthz", timeout=2).status_code == 200:
                return True
        except httpx.HTTPError:
            time.sleep(0.5)
    return False


def send_traffic(env: dict[str, str], rounds: int) -> tuple[int, str]:
    """Run the demo app and send the plan. Returns (number of unexpected results, a trace id)."""
    port = _free_port()
    APP_LOG.parent.mkdir(parents=True, exist_ok=True)
    log = APP_LOG.open("w", encoding="utf-8")  # the app's own logs stay out of the terminal
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", APP, "--port", str(port), "--log-level", "warning"],
        env=env,
        stdout=log,
        stderr=subprocess.STDOUT,
    )
    base, bad, trace = f"http://127.0.0.1:{port}", 0, ""
    try:
        if not _wait_ready(base, proc):
            typer.secho(f"error: the demo app did not start, see {APP_LOG}", fg="red", err=True)
            return 1, ""
        for path, expected in plan(rounds):
            try:
                r = httpx.get(base + path, timeout=10)
                ok = r.status_code == expected
                trace = trace or r.headers.get("x-llmops-trace", "").split("-")[0]
            except httpx.HTTPError as exc:
                ok, r = False, None
                typer.echo(f"  {path}: {type(exc).__name__}", err=True)
            bad += 0 if ok else 1
            if r is not None and not ok:
                typer.echo(f"  {path}: HTTP {r.status_code}, expected {expected}", err=True)
        time.sleep(3)  # > SDK flush interval, before the app is stopped
        return bad, trace
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.close()


def run_evals(env: dict[str, str]) -> bool:
    base = [sys.executable, "-m", "llmops_cli.main", "eval", "run", str(DATASET)]
    good = subprocess.run([*base, "-p", "v1"], env=env, capture_output=True, text=True)
    typer.echo(f"  eval v1: exit {good.returncode}")
    bad = subprocess.run(
        [*base, "-p", "bad-v1", "--baseline", "latest"], env=env, capture_output=True, text=True
    )
    gate = bad.stdout[bad.stdout.find("# Compare") :] if "# Compare" in bad.stdout else bad.stdout
    typer.echo(f"  eval bad-v1 vs v1: exit {bad.returncode} (3 = regression caught)\n")
    typer.echo(gate.strip())
    if good.returncode != 0 or bad.returncode != EXIT_REGRESSION:
        typer.echo((good.stderr + bad.stderr)[-800:], err=True)
        return False
    return True


def demo(
    rounds: int = typer.Option(20, min=1, max=1000, help="Traffic rounds (about 2 requests each)."),
    up: bool = typer.Option(True, "--up/--no-up", help="Start the demo services first."),
    evals: bool = typer.Option(True, "--evals/--no-evals", help="Run the example evals."),
    advanced: bool = typer.Option(
        False, "--advanced", help="Also start Prometheus, Loki, Grafana."
    ),
) -> None:
    """Start the demo app, send traffic, run the example evals, print where to look."""
    if not APP_FILE.exists():
        typer.secho(NEEDS_CHECKOUT, fg="yellow", err=True)
        raise typer.Exit(1)
    stack.load_dotenv()
    if up:
        typer.echo("starting the stack with the demo profile (first time builds images)...")
        if stack.up(demo=True, build=False, quiet=True, advanced=advanced) != 0:
            typer.secho("error: `docker compose up` failed", fg="red", err=True)
            raise typer.Exit(1)
        stack.load_dotenv()  # `up` may just have created .env
    u = stack.urls()
    env = demo_env(u)
    reqs = len(plan(rounds))
    typer.echo(f"sending {reqs} requests to the demo app (service 'demo', env {env['LLMOPS_ENV']})")
    bad, trace = send_traffic(env, rounds)
    typer.echo(f"  {reqs - bad}/{reqs} responses as expected")
    ok = bad == 0
    if evals:
        if DATASET.exists():
            typer.echo("running the example evals (judge = fake LLM)")
            ok = run_evals(env) and ok
        else:
            typer.echo(f"skipping evals: {DATASET} not found (run from the checkout)")
    typer.echo("\nopen:")
    typer.echo(f"  {u['server']}/apps/demo   (the demo app, in plain words)")
    if trace:
        typer.echo(f"  {u['server']}/requests/{trace}   (one request's story)")
    if advanced:
        for name in DASHBOARDS:
            typer.echo(f"  {u['grafana']}/d/llmops-{name}")
        typer.echo("Grafana panels fill within ~15 s (Prometheus scrape interval)")
    raise typer.Exit(0 if ok else 1)
