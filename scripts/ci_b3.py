"""Release-prep B3 stack checks (review-1 F-002, F-007, F-011) on real PostgreSQL.

1. A NUL character in a log line / span attribute (PostgreSQL refuses it) does not sink the rest of
   the batch: every row of the batch is stored.
2. A batch resent with the same X-LLMOps-Batch id (and a resent LLM event) is stored once.
3. Events accepted while PostgreSQL is stopped are stored after it is started again, none dropped.
"""

from __future__ import annotations

import secrets
import subprocess
import time

import httpx
from ci_lib import API_KEY, COMPOSE, SERVER, check
from ci_phase2 import psql_count

AUTH = {"Authorization": f"Bearer {API_KEY}"}


def dropped_total() -> float:
    """Rows the DB writer reports as not stored, all reasons together."""
    lines = httpx.get(f"{SERVER}/metrics", timeout=5).text.splitlines()
    return sum(
        float(line.rsplit(" ", 1)[1])
        for line in lines
        if line.startswith("llmops_rows_dropped_total{") and 'worker="db-writer"' in line
    )


def _base(service: str) -> dict:
    return {"service": service, "env": "ci"}


def _task(service: str, i: int = 0) -> dict:
    return _base(service) | {
        "type": "task",
        "ts": time.time() + i / 1000,
        "task": f"t{i}",
        "state": "success",
    }


def _llm(service: str, trace: str, span: str) -> dict:
    return _base(service) | {
        "type": "llm",
        "ts": time.time(),
        "trace_id": trace,
        "span_id": span,
        "provider": "ci",
        "model": "ci-model",
        "input_tokens": 3,
        "output_tokens": 4,
        "cost_usd": 0.0,
        "latency_ms": 5.0,
        "streaming": False,
    }


def _post(events: list[dict], batch_id: str | None = None) -> None:
    headers = AUTH | ({"X-LLMOps-Batch": batch_id} if batch_id else {})
    r = httpx.post(f"{SERVER}/v1/ingest", json=events, headers=headers, timeout=10)
    assert r.status_code == 202, f"ingest answered {r.status_code}: {r.text[:200]}"


def _count(table: str, service: str, extra: str = "") -> int:
    return psql_count(f"SELECT count(*) FROM {table} WHERE service = '{service}' {extra}")


def _expect(table: str, service: str, want: int, extra: str = "", settle_s: float = 0.0):
    def run() -> str | None:
        if settle_s:
            time.sleep(settle_s)
        n = _count(table, service, extra)
        return None if n == want else f"{table} has {n} rows for {service}, want {want}"

    return run


def _compose(*args: str) -> None:
    subprocess.run([*COMPOSE, *args], check=True, capture_output=True, text=True)


def nul_check() -> None:
    svc = "ci-b3-nul"
    trace, span = secrets.token_hex(16), secrets.token_hex(8)
    now = time.time()
    events = [
        _base(svc) | {"type": "log", "ts": now, "level": "INFO", "msg": "a\u0000b", "logger": "ci"},
        _base(svc)
        | {
            "type": "span",
            "trace_id": trace,
            "span_id": span,
            "name": "work",
            "kind": "internal",
            "start_ts": now,
            "duration_ms": 1.0,
            "status": "ok",
            "attrs": {"note": "x\u0000y"},
        },
        _llm(svc, trace, span),
        _task(svc),
    ]
    _post(events)
    check(
        "b3: NUL in a log line keeps its batch (log stored, NUL removed)",
        _expect("logs", svc, 1, "AND msg = 'ab'"),
    )
    check("b3: span with NUL in an attribute stored", _expect("spans", svc, 1))
    check("b3: llm call and task of the same batch stored", _expect("llm_calls", svc, 1))
    check("b3: task of the same batch stored", _expect("tasks", svc, 1))


def resend_check() -> None:
    svc, batch_id = "ci-b3-resend", "ci-" + secrets.token_hex(8)
    trace, span = secrets.token_hex(16), secrets.token_hex(8)
    events = [_task(svc), _llm(svc, trace, span)]
    _post(events, batch_id)
    check("b3: first copy stored", _expect("tasks", svc, 1))
    _post(events, batch_id)  # the SDK resends after a timeout: same batch id
    _post([events[1]])  # and an LLM event resent without an id
    check("b3: resent batch not stored twice (tasks)", _expect("tasks", svc, 1, settle_s=2))
    check("b3: resent llm event not stored twice", _expect("llm_calls", svc, 1))


def outage_check() -> None:
    svc, n = "ci-b3-outage", 20
    dropped = dropped_total()
    _compose("stop", "postgres")
    try:
        _post([_task(svc, i) for i in range(n)])  # accepted: the writer queue holds them
        time.sleep(5)  # long enough for the old code to give up (3 tries over about 1.5 s)
    finally:
        _compose("start", "postgres")
    check(
        "b3: events accepted during a PostgreSQL outage are stored afterwards",
        _expect("tasks", svc, n),
    )

    def not_dropped() -> str | None:
        now = dropped_total()
        return None if now == dropped else f"llmops_rows_dropped_total went from {dropped} to {now}"

    check("b3: nothing was counted as dropped", not_dropped)


def locks_check() -> None:
    """Background jobs and the migration take PostgreSQL advisory locks (F-017) and release them."""

    def none_left() -> str | None:
        n = psql_count("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory'")
        return None if n == 0 else f"{n} advisory lock(s) are still held"

    check("b4: no advisory lock stays held between job rounds", none_left)


def web_guard_check() -> None:
    """F-025: a foreign Host cannot read the UI API; HTML pages carry a CSP."""

    def rebinding_refused() -> str | None:
        ok = httpx.get(f"{SERVER}/api/v1/setup/status", timeout=10)
        bad = httpx.get(
            f"{SERVER}/api/v1/setup/status", headers={"Host": "evil.example.com"}, timeout=10
        )
        if ok.status_code != 200:
            return f"normal request answered {ok.status_code}"
        return None if bad.status_code == 421 else f"foreign Host answered {bad.status_code}"

    def html_has_csp() -> str | None:
        r = httpx.get(f"{SERVER}/index.html", timeout=10)
        csp = r.headers.get("content-security-policy", "")
        return None if "default-src 'self'" in csp else f"no CSP on /index.html ({csp!r})"

    check("b4: foreign Host header gets 421 on the UI API", rebinding_refused)
    check("b4: /index.html carries the Content-Security-Policy", html_has_csp)


def run() -> None:
    nul_check()
    resend_check()
    locks_check()
    web_guard_check()
    outage_check()
