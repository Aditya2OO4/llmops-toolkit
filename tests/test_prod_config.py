"""Phase 14: static checks of the production config (no Docker needed)."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import yaml

DOCKER = Path("docker")
PROD = yaml.safe_load((DOCKER / "docker-compose.prod.yml").read_text(encoding="utf-8"))
SERVICES = PROD["services"]


def test_private_services_publish_no_ports():
    for name in ("postgres", "prometheus", "loki"):
        assert "ports" not in SERVICES[name], name


def test_grafana_and_server_bind_to_loopback_only():
    for name in ("grafana", "llmops-server"):
        ports = SERVICES[name]["ports"]
        assert ports and all(p.startswith("127.0.0.1:") for p in ports), (name, ports)


def test_only_caddy_is_public_and_every_service_restarts():
    def is_public(service: dict) -> bool:
        return any(not p.startswith("127.0.0.1:") for p in service.get("ports", []))

    public = [name for name, service in SERVICES.items() if is_public(service)]
    assert public == ["caddy"]
    assert {s.get("restart") for s in SERVICES.values()} == {"unless-stopped"}


def test_secrets_are_required_not_defaulted():
    text = (DOCKER / "docker-compose.prod.yml").read_text(encoding="utf-8")
    for var in ("LLMOPS_API_KEY", "LLMOPS_POSTGRES_PASSWORD", "LLMOPS_GRAFANA_ADMIN_PASSWORD"):
        uses = re.findall(rf"\$\{{{var}([^}}]*)\}}", text)
        assert uses and all(u.startswith(":?") for u in uses), (var, uses)


def test_caddy_exposes_only_the_sdk_endpoints_and_guard_js():
    caddyfile = (DOCKER / "caddy" / "Caddyfile").read_text(encoding="utf-8")
    (matcher,) = re.findall(r"@public path (.+)", caddyfile)
    # /guard.js: the click-timing script must load through Caddy (review-1 F-005)
    assert matcher.split() == ["/v1/ingest", "/v1/services", "/healthz", "/guard.js"]
    assert 'respond "not found" 404' in caddyfile


def test_alert_rules_cover_the_required_cases_and_use_known_metrics():
    rules = yaml.safe_load((DOCKER / "prometheus" / "alerts.yml").read_text(encoding="utf-8"))
    alerts = {r["alert"]: r for g in rules["groups"] for r in g["rules"]}
    assert set(alerts) == {
        "LlmopsHighErrorRate",
        "LlmopsLlmCostSpike",
        "LlmopsEvalScoreDrop",
        "LlmopsIngestDown",
    }
    metrics_doc = Path("docs/METRICS.md").read_text(encoding="utf-8")
    known = set(re.findall(r"^\| (\w+) \|", metrics_doc, re.M)) | {"up"}
    for name, rule in alerts.items():
        used = set(re.findall(r"\b([a-z_]+)[{\[]", rule["expr"]))  # metric{...} or metric[...]
        assert used and used <= known, (name, used - known)
        assert rule["for"] and rule["labels"]["severity"] and rule["annotations"]["summary"]


def test_both_stacks_load_the_rules():
    prom = yaml.safe_load((DOCKER / "prometheus" / "prometheus.yml").read_text(encoding="utf-8"))
    assert prom["rule_files"] == ["/etc/prometheus/alerts.yml"]
    dev = yaml.safe_load((DOCKER / "docker-compose.yml").read_text(encoding="utf-8"))
    for compose in (dev, PROD):
        vols = compose["services"]["prometheus"]["volumes"]
        assert "./prometheus/alerts.yml:/etc/prometheus/alerts.yml:ro" in vols


def test_prod_env_file_is_git_ignored_but_examples_are_not():
    def ignored(path: str) -> bool:
        return subprocess.run(["git", "check-ignore", "-q", path]).returncode == 0

    assert ignored(".env.prod") and ignored(".env")
    assert not ignored(".env.prod.example") and not ignored(".env.prod.ci")
