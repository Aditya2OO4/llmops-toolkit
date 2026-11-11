"""`llmops doctor`: is the SDK config sane, the server reachable, the key accepted, and are
events arriving? Prints one line per check; exit 1 if any check FAILs (WARN does not fail)."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx
import typer

from llmops_cli import stack

OK, WARN, FAIL, SKIP = "OK", "WARN", "FAIL", "SKIP"
_COLORS = {OK: "green", WARN: "yellow", FAIL: "red", SKIP: "blue"}
OPTIONAL = "not running (optional: `llmops up --advanced`)"


@dataclass
class Result:
    name: str
    status: str
    detail: str = ""


def _ago(ts: float) -> str:
    s = max(0, int(time.time() - ts))
    return f"{s}s ago" if s < 120 else f"{s // 60}m ago"


def check_config(url: str, key: str) -> list[Result]:
    out = [Result("LLMOPS_URL", OK if url else FAIL, url or "empty: the SDK sends nothing")]
    out.append(
        Result("LLMOPS_API_KEY", OK, "set")
        if key
        else Result("LLMOPS_API_KEY", FAIL, "LLMOPS_API_KEY not set")
    )
    return out


def check_server(url: str, key: str, service: str | None, max_age_s: float) -> list[Result]:
    try:
        r = httpx.get(f"{url.rstrip('/')}/healthz", timeout=5)
        r.raise_for_status()
    except httpx.HTTPError as exc:
        hint = " - is the stack up? (`llmops up`)" if _is_local(url) else ""
        return [Result("server reachable", FAIL, f"{url}: {type(exc).__name__}{hint}")]
    out = [Result("server reachable", OK, url)]
    if not key:  # an empty `Bearer ` header is not even a valid HTTP header
        return [*out, Result("API key accepted", SKIP, "LLMOPS_API_KEY not set")]
    try:
        r = httpx.get(
            f"{url.rstrip('/')}/v1/services",
            headers={"Authorization": f"Bearer {key}"},
            timeout=5,
        )
    except httpx.HTTPError as exc:
        return [*out, Result("API key accepted", FAIL, type(exc).__name__)]
    if r.status_code == 401:
        return [*out, Result("API key accepted", FAIL, "401: LLMOPS_API_KEY does not match")]
    if r.status_code != 200:
        return [*out, Result("API key accepted", FAIL, f"HTTP {r.status_code}")]
    out.append(Result("API key accepted", OK))
    rows = r.json().get("services", [])
    if not rows:
        detail = "none since the server started - run your app or `llmops demo`"
        return [*out, Result("events arriving", FAIL, detail)]
    out.append(Result("events arriving", OK, f"{len(rows)} service/env pair(s)"))
    for row in rows[:10]:
        counts = ", ".join(f"{k} {v}" for k, v in sorted(row["events"].items()))
        status = OK if time.time() - row["last_seen"] <= max_age_s else WARN
        name = f"  {row['service']} / {row['env']}"
        out.append(Result(name, status, f"{_ago(row['last_seen'])}: {counts}"))
    if service and not any(row["service"] == service for row in rows):
        out.append(Result(f"events from '{service}'", FAIL, "none since the server started"))
    return out


def _is_local(url: str) -> bool:
    return (urlparse(url).hostname or "") in ("localhost", "127.0.0.1", "::1")


def check_local_stack() -> list[Result]:
    """Prometheus scraping the server and Grafana healthy (only for a local server)."""
    u = stack.urls()
    out = []
    try:
        r = httpx.get(f"{u['prometheus']}/api/v1/targets", timeout=5)
        targets = r.json()["data"]["activeTargets"]
        up = [t for t in targets if t.get("health") == "up"]
        status = OK if up else WARN
        out.append(Result("prometheus scraping", status, f"{len(up)}/{len(targets)} targets up"))
    except httpx.TransportError:  # core mode: the advanced tools are simply not started
        out.append(Result("prometheus scraping", SKIP, OPTIONAL))
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        out.append(Result("prometheus scraping", WARN, f"{u['prometheus']}: {type(exc).__name__}"))
    try:
        ok = httpx.get(f"{u['grafana']}/api/health", timeout=5).json().get("database") == "ok"
        out.append(Result("grafana", OK if ok else WARN, u["grafana"]))
    except httpx.TransportError:
        out.append(Result("grafana", SKIP, OPTIONAL))
    except (httpx.HTTPError, ValueError) as exc:
        out.append(Result("grafana", WARN, f"{u['grafana']}: {type(exc).__name__}"))
    return out


def doctor(
    service: str = typer.Option(None, help="Fail unless this service has sent events."),
    max_age: float = typer.Option(300, help="Seconds since last event before a WARN."),
) -> None:
    """Check config, server, API key and that events are arriving."""
    stack.load_dotenv()
    url = os.getenv("LLMOPS_URL") or stack.urls()["server"]
    key = os.getenv("LLMOPS_API_KEY", "")
    results = check_config(url, key)
    results += check_server(url, key, service, max_age)
    if _is_local(url):
        results += check_local_stack()
    for r in results:
        mark = typer.style(f"{r.status:<5}", fg=_COLORS[r.status])
        typer.echo(f"{mark} {r.name:<28} {r.detail}")
    failed = [r for r in results if r.status == FAIL]
    typer.echo(f"\n{'all good' if not failed else f'{len(failed)} problem(s)'}")
    raise typer.Exit(1 if failed else 0)
