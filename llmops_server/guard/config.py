"""guard.yaml (packaged defaults) merged with an optional file at LLMOPS_GUARD_CONFIG."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

DEFAULT_FILE = Path(__file__).with_name("guard.yaml")
BROWSER_RULES = ("GUARD-006", "GUARD-007", "GUARD-008", "GUARD-009")
AGENTS_FILE = Path(__file__).with_name("agents.yaml")


def _read(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a mapping at the top level")
    return data


def load(path: str = "", browser_rules: bool = False) -> dict[str, Any]:
    """{"rules": {...}, "sensitive_routes": [...], "allow_clients": [...]}; rules merge per key."""
    data = _read(DEFAULT_FILE)
    if path:
        extra = _read(Path(path))
        for rule_id, values in (extra.get("rules") or {}).items():
            data["rules"].setdefault(rule_id, {}).update(values or {})
        for key in ("sensitive_routes", "allow_clients"):
            if key in extra:
                data[key] = list(extra[key] or [])
    if browser_rules:  # LLMOPS_GUARD_BROWSER_RULES=true
        for rule_id in BROWSER_RULES:
            data["rules"][rule_id]["enabled"] = True
    return data


def declared_agents() -> dict[str, str]:
    return {str(k): str(v) for k, v in _read(AGENTS_FILE)["declared"].items()}
