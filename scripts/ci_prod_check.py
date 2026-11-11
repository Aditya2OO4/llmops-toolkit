"""`prod` CI job: checks on the running production compose (docker/docker-compose.prod.yml).

- HTTPS through Caddy, verified against Caddy's own root CA (LLMOPS_DOMAIN=localhost in CI)
- ingest without / with a wrong key is 401, with the key 202; plain HTTP redirects to HTTPS
- private paths (/ui, /metrics, Grafana) are not served through the public entry point
- Postgres, Prometheus and Loki publish no host ports; Grafana and the server only on 127.0.0.1
- the alert rules are loaded and evaluate without errors; promtool accepts them
- the retention job runs
- review-1 F-005: /guard.js and a beacon report go through Caddy; the server takes the visitor's
  address from X-Forwarded-For (trusted from Caddy only), so the stored id is not Caddy's; the Guard
  salt reaches the container. F-004: neither Caddy nor uvicorn writes an access log line for it.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
from ci_lib import check, summary

ENV_FILE = os.getenv("PROD_ENV_FILE", ".env.prod")
COMPOSE = ["docker", "compose", "--env-file", ENV_FILE, "-f", "docker/docker-compose.prod.yml"]
HTTPS = f"https://localhost:{os.getenv('LLMOPS_HTTPS_PORT', '443')}"
HTTP = f"http://localhost:{os.getenv('LLMOPS_HTTP_PORT', '80')}"
ALERTS = {"LlmopsHighErrorRate", "LlmopsLlmCostSpike", "LlmopsEvalScoreDrop", "LlmopsIngestDown"}
NOT_PUBLISHED = ("postgres", "prometheus", "loki")
LOOPBACK_ONLY = ("grafana", "llmops-server")


def _env() -> dict[str, str]:
    values = {}
    for line in Path(ENV_FILE).read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, _, value = line.partition("=")
            values[key.strip()] = value.strip()
    return values


API_KEY = _env().get("LLMOPS_API_KEY", "")
BEACON_KEY = _env().get("LLMOPS_BEACON_KEY", "")
SALT = _env().get("LLMOPS_GUARD_SALT", "")
CADDY_IP = _env().get("LLMOPS_CADDY_IP", "172.29.53.10")
PROBE_UA, PROBE_PAGE = "ci-proxy-check/1.0", "/proxy-check"
EVENT = [{"type": "queue", "service": "prod-check", "env": "ci", "ts": time.time(), "queue": "q",
          "depth": 1}]  # fmt: skip


def _exec(service: str, *cmd: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [*COMPOSE, "exec", "-T", service, *cmd], capture_output=True, text=True, timeout=60
    )


def _root_ca() -> str:
    """Caddy's local root certificate, saved to a temp file for httpx `verify`."""
    proc = _exec("caddy", "cat", "/data/caddy/pki/authorities/local/root.crt")
    if proc.returncode != 0 or "BEGIN CERTIFICATE" not in proc.stdout:
        raise AssertionError(f"no Caddy root CA yet: {proc.stderr.strip()[:200]}")
    path = Path(tempfile.gettempdir()) / "llmops-caddy-root.crt"
    path.write_text(proc.stdout, encoding="utf-8")
    return str(path)


CA: dict[str, str] = {}


def _client() -> httpx.Client:
    return httpx.Client(verify=CA["path"], timeout=10)


def _tls_ok() -> str | None:
    CA["path"] = _root_ca()
    with _client() as c:
        r = c.get(f"{HTTPS}/healthz")
    return None if r.status_code == 200 else f"HTTP {r.status_code}"


def _ingest(headers: dict[str, str], expect: int):
    def fn() -> str | None:
        with _client() as c:
            r = c.post(f"{HTTPS}/v1/ingest", json=EVENT, headers=headers)
        return None if r.status_code == expect else f"HTTP {r.status_code}, expected {expect}"

    return fn


def _redirect() -> str | None:
    r = httpx.get(f"{HTTP}/v1/ingest", timeout=10)
    location = r.headers.get("location", "")
    ok = r.status_code in (301, 308) and location.startswith("https://")
    return None if ok else f"HTTP {r.status_code} location={location!r}"


def _private_paths() -> str | None:
    exposed = []
    with _client() as c:
        for path in (
            "/ui/traces/" + "0" * 32,
            "/metrics",
            "/",
            "/api/health",
            "/d/llmops-overview",
        ):
            if c.get(HTTPS + path).status_code != 404:
                exposed.append(path)
    return f"served publicly: {exposed}" if exposed else None


def _publishers() -> dict[str, list[dict]]:
    out = subprocess.run([*COMPOSE, "ps", "--format", "json"], capture_output=True, text=True)
    text = out.stdout.strip()
    rows = json.loads(text) if text.startswith("[") else [json.loads(x) for x in text.splitlines()]
    return {r["Service"]: [p for p in r.get("Publishers") or [] if p.get("PublishedPort")]
            for r in rows}  # fmt: skip


def _ports() -> str | None:
    pubs = _publishers()
    problems = [f"{s} publishes {pubs[s]}" for s in NOT_PUBLISHED if pubs.get(s)]
    for s in LOOPBACK_ONLY:
        if not pubs.get(s):
            problems.append(f"{s} not reachable on loopback")
        problems += [f"{s} on {p['URL']}" for p in pubs.get(s, []) if p["URL"] != "127.0.0.1"]
    caddy = {p["TargetPort"] for p in pubs.get("caddy", [])}
    if not {80, 443} <= caddy:
        problems.append(f"caddy targets {sorted(caddy)}")
    return "; ".join(problems) or None


def _prometheus_closed() -> str | None:
    with socket.socket() as s:
        s.settimeout(2)
        reachable = s.connect_ex(("127.0.0.1", 9090)) == 0
    return "Prometheus answers on host port 9090" if reachable else None


def _rules_loaded() -> str | None:
    proc = _exec("prometheus", "wget", "-q", "-O", "-", "http://localhost:9090/api/v1/rules")
    groups = json.loads(proc.stdout or "{}").get("data", {}).get("groups", [])
    rules = {r["name"]: r for g in groups for r in g["rules"]}
    missing = ALERTS - set(rules)
    if missing:
        return f"rules not loaded: {sorted(missing)}"
    bad = {
        n: (r.get("health"), r.get("lastError"))
        for n, r in rules.items()
        if r.get("health") != "ok"
    }
    return f"rules not healthy yet: {bad}" if bad else None


def _promtool() -> str | None:
    proc = _exec("prometheus", "promtool", "check", "rules", "/etc/prometheus/alerts.yml")
    return None if proc.returncode == 0 else (proc.stdout + proc.stderr)[-300:]


def _retention() -> str | None:
    proc = _exec("llmops-server", "python", "-m", "llmops_server.retention", "--once")
    print(proc.stdout.strip())
    return None if proc.returncode == 0 and "deleted" in proc.stdout else proc.stderr[-300:]


def _guard_js() -> str | None:
    with _client() as c:
        r = c.get(f"{HTTPS}/guard.js")
    ok = r.status_code == 200 and "javascript" in r.headers.get("content-type", "")
    return None if ok else f"HTTP {r.status_code} {r.headers.get('content-type')}"


def _beacon_through_caddy() -> str | None:
    tap = {"type": "interaction", "service": "prod-check", "env": "ci", "ts": time.time(),
           "page": PROBE_PAGE, "input_mode": "mouse"}  # fmt: skip
    headers = {"content-type": "text/plain", "user-agent": PROBE_UA}
    with _client() as c:
        r = c.post(
            f"{HTTPS}/v1/ingest?key={BEACON_KEY}", content=json.dumps([tap]), headers=headers
        )
    ok = r.status_code == 202 and r.json().get("accepted") == 1
    return None if ok else f"HTTP {r.status_code} {r.text[:200]}"


def _visitor_id(ip: str) -> str:
    code = (
        "import sys; from llmops_toolkit.instrumentation.client_id import client_attrs; "
        "print(client_attrs({'client': (sys.argv[1], 0), "
        f"'headers': [(b'user-agent', b'{PROBE_UA}')]}}, sys.argv[2])['client.id'])"
    )
    return _exec("llmops-server", "python", "-c", code, ip, SALT).stdout.strip()


def _not_caddys_address() -> str | None:
    sql = f"select client from interactions where page = '{PROBE_PAGE}' order by id desc limit 1"
    proc = _exec("postgres", "psql", "-U", "llmops", "-d", "llmops", "-tAc", sql)
    stored = proc.stdout.strip()
    if not stored:
        raise AssertionError(f"beacon row not stored yet {proc.stderr.strip()[:200]}")
    caddy = _visitor_id(CADDY_IP)
    print(f"  stored visitor id {stored}; id for Caddy's address {caddy}")
    return f"visitor id is Caddy's ({stored}): proxy headers not used" if stored == caddy else None


def _salt_reaches_server() -> str | None:
    seen = _exec("llmops-server", "printenv", "LLMOPS_GUARD_SALT").stdout.strip()
    return None if SALT and seen == SALT else f"LLMOPS_GUARD_SALT in the container: {seen!r}"


def _no_access_log_lines() -> str | None:
    out = subprocess.run([*COMPOSE, "logs", "--no-color", "caddy", "llmops-server"],
                         capture_output=True, text=True, timeout=60)  # fmt: skip
    leaks = [ln for ln in out.stdout.splitlines() if "/v1/ingest" in ln or PROBE_UA in ln]
    return f"access log lines: {leaks[:3]}" if leaks else None


def _grafana_loopback() -> str | None:
    port = os.getenv("LLMOPS_GRAFANA_PORT", "3000")
    r = httpx.get(f"http://127.0.0.1:{port}/api/health", timeout=10)
    return None if r.status_code == 200 else f"HTTP {r.status_code}"


def main() -> None:
    if not API_KEY:
        sys.exit(f"no LLMOPS_API_KEY in {ENV_FILE}")
    check("https via Caddy (verified with its root CA)", _tls_ok)
    check("ingest without key is 401", _ingest({}, 401))
    check("ingest with wrong key is 401", _ingest({"Authorization": "Bearer wrong"}, 401))
    check("ingest with key is 202", _ingest({"Authorization": f"Bearer {API_KEY}"}, 202))
    check("http redirects to https", _redirect)
    check("/ui, /metrics, Grafana not public", _private_paths)
    check("postgres/prometheus/loki ports not published", _ports)
    check("prometheus unreachable from the host", _prometheus_closed)
    check("grafana on 127.0.0.1 only (SSH tunnel)", _grafana_loopback)
    check("alert rules loaded and healthy", _rules_loaded)
    check("promtool check rules", _promtool)
    check("retention job runs", _retention)
    check("/guard.js served through Caddy", _guard_js)
    check("beacon report through Caddy accepted", _beacon_through_caddy)
    check("visitor address from X-Forwarded-For, not Caddy's", _not_caddys_address)
    check("Guard salt reaches the server container", _salt_reaches_server)
    check("no access log lines for ingest (Caddy, uvicorn)", _no_access_log_lines)
    summary()


if __name__ == "__main__":
    main()
