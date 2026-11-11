"""review-1 F-004 / F-005: what the shipped stack logs, and the beacon behind Caddy (config only).

The running stack is checked by the `prod` CI job (scripts/ci_prod_check.py); these tests pin the
settings so they cannot drift back.
"""

from __future__ import annotations

import ipaddress
import re
from pathlib import Path

import pytest
import yaml

from llmops_server import serve

ROOT = Path(__file__).resolve().parent.parent
DOCKER = ROOT / "docker"
CADDYFILE = (DOCKER / "caddy" / "Caddyfile").read_text(encoding="utf-8")
GUARD_VARS = ("LLMOPS_GUARD_SALT", "LLMOPS_GUARD_BROWSER_RULES", "LLMOPS_GUARD_CONFIG",
              "LLMOPS_BEACON_KEY", "LLMOPS_BEACON_ALLOWED_ORIGINS")  # fmt: skip


def compose(name: str) -> dict:
    return yaml.safe_load((DOCKER / name).read_text(encoding="utf-8"))


def caddy_lines() -> list[str]:
    return [ln.split("#", 1)[0].strip() for ln in CADDYFILE.splitlines()]


def test_uvicorn_runs_without_access_log_and_with_proxy_headers(monkeypatch):
    import uvicorn

    seen: dict = {}
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: seen.update(kw))
    serve.start("127.0.0.1", 8765)
    assert seen["access_log"] is False and seen["proxy_headers"] is True


def test_caddy_writes_no_access_log():
    assert "log" not in caddy_lines()  # a bare `log` logs every visitor's IP, URL (key) and UA


def test_caddy_routes_guard_js():
    public = next(ln for ln in caddy_lines() if ln.startswith("@public"))
    assert "/guard.js" in public.split()


@pytest.mark.parametrize("name", ["docker-compose.yml", "docker-compose.prod.yml"])
def test_every_service_has_a_log_size_limit(name):
    for svc, spec in compose(name)["services"].items():
        opts = (spec.get("logging") or {}).get("options") or {}
        assert opts.get("max-size") and opts.get("max-file"), f"{name}: {svc}"


@pytest.mark.parametrize("name", ["docker-compose.yml", "docker-compose.prod.yml"])
def test_guard_settings_reach_the_server(name):
    env = compose(name)["services"]["llmops-server"]["environment"]
    assert [v for v in GUARD_VARS if v not in env] == []


def test_prod_server_trusts_forwarded_headers_from_caddy_only():
    spec = compose("docker-compose.prod.yml")
    caddy_ip = spec["services"]["caddy"]["networks"]["llmops"]["ipv4_address"]
    trusted = spec["services"]["llmops-server"]["environment"]["FORWARDED_ALLOW_IPS"]
    resolved = re.sub(r"\$\{[A-Z_]+:-([^}]+)\}", r"\1", f"{caddy_ip}|{trusted}").split("|")
    assert resolved[0] == resolved[1] and "*" not in resolved[1]
    subnet = spec["networks"]["llmops"]["ipam"]["config"][0]["subnet"]
    net = ipaddress.ip_network(re.sub(r"\$\{[A-Z_]+:-([^}]+)\}", r"\1", subnet))
    caddy, gateway = ipaddress.ip_address(resolved[0]), next(net.hosts())
    assert caddy in net
    # visitor ids use the /24 prefix: Caddy must not share one with the address visitors arrive from
    assert ipaddress.ip_network(f"{caddy}/24", strict=False) != ipaddress.ip_network(
        f"{gateway}/24", strict=False
    )
