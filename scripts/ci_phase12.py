"""Phase 12 checks: online eval.

Two demo apps run side by side: ON (LLMOPS_ONLINE_EVAL_SAMPLE=1.0) and OFF (sample 0). They get
the same /llm requests interleaved (order alternates every round), so machine noise hits both
equally. Acceptance:
- ON's requests produce `eval` events with mode=online, tied to each request's trace_id, with
  the judge span in that trace; OFF's produce none.
- added request latency (median of the per-round ON - OFF differences) < 5 ms, or < 3 %.
The app's LLM and the judge are two separate fake LLM processes on the host: as in production
(the judge is another provider), and with no Docker port proxy in the measured request path.
"""

from __future__ import annotations

import os
import statistics
import subprocess
import sys
import time

import httpx
from ci_lib import API_KEY, SERVER, check
from ci_phase4 import SERVICE, _free_port, _prom_via_grafana
from ci_phase5 import psql_count, sql_at_least

WARMUP, ROUNDS = 20, 200
MAX_ADDED_MS, MAX_ADDED_PCT = 5.0, 3.0


def _wait(base: str, proc: subprocess.Popen, what: str) -> None:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        try:
            if httpx.get(f"{base}/healthz", timeout=2).status_code == 200:
                return
        except httpx.HTTPError:
            time.sleep(0.5)
    proc.kill()
    raise AssertionError(f"{what} did not start")


def _start_fake_llm() -> tuple[subprocess.Popen, str]:
    port = _free_port()
    cmd = [sys.executable, "-m", "uvicorn", "examples.fake_llm.app:app", "--port", str(port)]
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    _wait(base, proc, "host fake LLM")
    return proc, f"{base}/v1"


def _start(sample: str, llm_url: str, judge_url: str) -> tuple[subprocess.Popen, str]:
    port = _free_port()
    env = {
        **os.environ,
        "LLMOPS_URL": SERVER,
        "LLMOPS_API_KEY": API_KEY,
        "LLMOPS_ENV": "ci",
        "LLMOPS_DEMO_LLM_BASE_URL": llm_url,
        "LLMOPS_ONLINE_EVAL_SAMPLE": sample,
        "LLMOPS_JUDGE_PROVIDER": "fake",
        "LLMOPS_JUDGE_MODEL": "fake-judge",
        "LLMOPS_JUDGE_BASE_URL": judge_url,
    }
    cmd = [sys.executable, "-m", "uvicorn", "examples.demo_app.app:app", "--port", str(port)]
    proc = subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    _wait(base, proc, f"demo app (sample={sample})")
    return proc, base


def _stop(proc: subprocess.Popen) -> None:
    proc.terminate()  # SIGTERM: uvicorn exits cleanly, atexit drains online eval + flushes
    try:
        proc.wait(15)
    except subprocess.TimeoutExpired:
        proc.kill()


def _drive() -> dict[str, dict[str, list]]:
    """{"on"/"off": {"ms": [...], "traces": [...]}} for the measured rounds (plus warmup traces)."""
    (llm, llm_url), (judge, judge_url) = _start_fake_llm(), _start_fake_llm()
    apps = {"on": _start("1.0", llm_url, judge_url), "off": _start("0.0", llm_url, judge_url)}
    out: dict[str, dict[str, list]] = {k: {"ms": [], "traces": []} for k in apps}
    try:
        with httpx.Client(timeout=10) as client:
            for i in range(WARMUP + ROUNDS):
                order = ("on", "off") if i % 2 else ("off", "on")
                for name in order:
                    t0 = time.perf_counter()
                    r = client.get(f"{apps[name][1]}/llm", params={"prompt": f"question {i}"})
                    ms = (time.perf_counter() - t0) * 1000
                    r.raise_for_status()
                    out[name]["traces"].append(r.headers["x-llmops-trace"].split("-")[0])
                    if i >= WARMUP:
                        out[name]["ms"].append(ms)
        time.sleep(3)  # > SDK flush interval
    finally:
        for proc, _ in apps.values():
            _stop(proc)
        _stop(judge)
        _stop(llm)
    return out


def _in(traces: list[str]) -> str:
    return "(" + ",".join(f"'{t}'" for t in traces) + ")"


def run() -> None:
    data = _drive()
    on, off = data["on"], data["off"]
    n = len(on["traces"])
    online = (
        "FROM eval_scores e JOIN eval_runs r ON r.run_id = e.run_id "
        f"WHERE r.mode = 'online' AND r.service = '{SERVICE}'"
    )
    check(
        f"online eval scores for live requests ({n})",
        sql_at_least(
            f"SELECT count(DISTINCT e.trace_id) {online} AND e.evaluator = 'relevance' "
            f"AND e.trace_id IN {_in(on['traces'])}",
            n,
        ),
    )
    check(
        "online score case_id = the request's LLM call",
        sql_at_least(
            f"SELECT count(*) {online} AND e.trace_id IN {_in(on['traces'])} AND EXISTS ("
            "SELECT 1 FROM llm_calls l WHERE l.trace_id = e.trace_id AND l.span_id = e.case_id "
            "AND l.model = 'fake-model')",
            n,
        ),
    )
    check(
        "judge span in the request's trace",
        sql_at_least(
            "SELECT count(DISTINCT trace_id) FROM spans WHERE name = 'judge relevance' "
            f"AND trace_id IN {_in(on['traces'])}",
            n,
        ),
    )

    def off_has_none() -> str | None:
        hits = psql_count(
            f"SELECT count(*) FROM eval_scores WHERE trace_id IN {_in(off['traces'])}"
        )
        return None if hits == 0 else f"{hits} scores for sample=0 requests"

    check("sample=0 app produced no scores", off_has_none)
    check(
        "metric llmops_eval_score mode=online",
        _prom_via_grafana(
            f'llmops_eval_score{{service="{SERVICE}",mode="online",evaluator="relevance"}}'
        ),
    )

    med_on, med_off = statistics.median(on["ms"]), statistics.median(off["ms"])
    added = statistics.median(a - b for a, b in zip(on["ms"], off["ms"], strict=True))
    pct = 100 * added / med_off if med_off else 0.0
    q = statistics.quantiles
    print(
        f"\nrequest latency over {ROUNDS} interleaved rounds (ms): "
        f"OFF median {med_off:.2f} p95 {q(off['ms'], n=20)[-1]:.2f} | "
        f"ON median {med_on:.2f} p95 {q(on['ms'], n=20)[-1]:.2f} | "
        f"added (median paired diff) {added:+.2f} ms ({pct:+.1f} %)"
    )
    check(
        f"online eval adds < {MAX_ADDED_MS:.0f} ms or < {MAX_ADDED_PCT:.0f}% (median)",
        lambda: (
            None
            if added < MAX_ADDED_MS or pct < MAX_ADDED_PCT
            else f"added {added:.2f} ms ({pct:.1f} %)"
        ),
    )
