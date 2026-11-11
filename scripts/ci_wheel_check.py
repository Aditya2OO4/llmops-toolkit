"""Install the built wheel in a clean venv OUTSIDE the repo and run the README quick start.

Usage: python scripts/ci_wheel_check.py dist/llmops_toolkit-*.whl
Optional: WHEEL_CHECK_DB_URL=postgresql+psycopg://... runs the server on that database.
Proves (review-1 F-001, F-028): the wheel has no top-level `cli`, carries the built UI; `llmops`
without the cli extra prints a hint; `llmops server` starts with no checkout and no Docker, serves
the UI at /, accepts an event sent by the SDK exactly as the README shows; `llmops doctor` passes;
`llmops demo` and `llmops up` say they need the checkout.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

import httpx

OK: list[str] = []
SDK_SNIPPET = """
import llmops_toolkit as lo
lo.init(service="wheel-check")
with lo.span("hello"):
    pass
"""


def check(cond: bool, what: str, detail: str = "") -> None:
    print(f"{'OK  ' if cond else 'FAIL'} {what}{(' - ' + detail) if detail else ''}", flush=True)
    if not cond:
        raise SystemExit(1)
    OK.append(what)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def run(cmd: list[str], cwd: Path, env: dict, timeout: float = 600) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)


def check_wheel_contents(wheel: Path) -> None:
    names = zipfile.ZipFile(wheel).namelist()
    tops = sorted({n.split("/")[0] for n in names if "/" in n and ".dist-info" not in n})
    check(tops == ["llmops_cli", "llmops_server", "llmops_toolkit"], "wheel top-level", str(tops))
    check("llmops_server/static/index.html" in names, "wheel carries the built UI")
    assets = [n for n in names if n.startswith("llmops_server/static/assets/")]
    check(len(assets) > 5, "wheel carries the UI assets", f"{len(assets)} files")


def main(wheel_arg: str) -> None:
    wheel = Path(wheel_arg).resolve()
    check_wheel_contents(wheel)
    work = Path(tempfile.mkdtemp(prefix="llmops-wheel-"))  # outside the repo: no checkout here
    venv = work / "venv"
    subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)
    bin_dir = venv / ("Scripts" if os.name == "nt" else "bin")
    py, llmops = bin_dir / "python", bin_dir / "llmops"
    env = {k: v for k, v in os.environ.items() if not k.startswith("LLMOPS_")}
    env["PYTHONIOENCODING"] = "utf-8"
    app = work / "app"
    app.mkdir()

    r = run([str(py), "-m", "pip", "install", "-q", str(wheel)], app, env)
    check(r.returncode == 0, "pip install <wheel> (no extras)", r.stderr[-400:])
    r = run([str(llmops), "version"], app, env)
    check(r.returncode == 1 and "llmops-toolkit[cli]" in r.stderr, "llmops without typer: hint")
    check("Traceback" not in r.stderr, "llmops without typer: no traceback")

    r = run([str(py), "-m", "pip", "install", "-q", f"{wheel}[cli,server]"], app, env)
    check(r.returncode == 0, "pip install <wheel>[cli,server]", r.stderr[-400:])
    r = run([str(llmops), "version"], app, env)
    expected = wheel.name.split("-")[1]
    check(r.returncode == 0 and r.stdout.strip() == expected, "llmops version", r.stdout.strip())

    port = free_port()
    log = (work / "server.log").open("w", encoding="utf-8")
    db_url = os.getenv("WHEEL_CHECK_DB_URL", "")
    server_env = {**env, "LLMOPS_DB_URL": db_url} if db_url else env
    print(f"database: {'PostgreSQL' if db_url else 'SQLite (default)'}", flush=True)
    server = subprocess.Popen(
        [str(llmops), "server", "--port", str(port)],
        cwd=app,
        env=server_env,
        stdout=log,
        stderr=log,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        up = False
        for _ in range(120):
            try:
                up = httpx.get(f"{base}/healthz", timeout=2).status_code == 200
            except httpx.HTTPError:
                pass
            if up or server.poll() is not None:
                break
            time.sleep(0.5)
        check(up, "llmops server: /healthz", (work / "server.log").read_text()[-800:])
        home = httpx.get(f"{base}/", timeout=5)
        check(home.status_code == 200 and '<div id="root">' in home.text, "UI served at /")
        env_file = (app / ".env").read_text(encoding="utf-8")
        key = next(ln.split("=", 1)[1] for ln in env_file.splitlines() if "LLMOPS_API_KEY=" in ln)
        check(len(key) >= 20, "llmops server created an API key in .env")

        sdk_env = {**env, "LLMOPS_URL": base, "LLMOPS_API_KEY": key}
        r = run([str(py), "-c", SDK_SNIPPET], app, sdk_env, timeout=60)
        check(r.returncode == 0, "README SDK snippet runs", r.stderr[-400:])
        r = run([str(llmops), "doctor", "--service", "wheel-check"], app, sdk_env, timeout=60)
        check(
            r.returncode == 0,
            "llmops doctor --service wheel-check",
            r.stdout[-600:] * (r.returncode != 0),
        )
    finally:
        server.terminate()
        try:
            server.wait(15)
        except subprocess.TimeoutExpired:
            server.kill()
        log.close()

    r = run([str(llmops), "demo"], app, env)
    check(r.returncode == 1 and "checkout" in r.stderr, "llmops demo without checkout: message")
    r = run([str(llmops), "up"], app, env)
    check(r.returncode == 1 and "checkout" in r.stderr, "llmops up without checkout: message")
    print(f"\nwheel check: {len(OK)} checks OK")


if __name__ == "__main__":
    main(sys.argv[1])
