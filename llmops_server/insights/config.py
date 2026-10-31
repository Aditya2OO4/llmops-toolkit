"""Thresholds from insights.yaml, optionally overridden by a file at LLMOPS_INSIGHTS_CONFIG."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

DEFAULT_FILE = Path(__file__).with_name("insights.yaml")


@dataclass(frozen=True)
class InsightsConfig:
    rules: dict[str, dict[str, Any]] = field(default_factory=dict)
    resolve_after_s: float = 600.0
    snooze_s: float = 86_400.0
    guard: dict[str, Any] = field(default_factory=dict)  # guard.yaml settings that are not rules

    def enabled(self, rule_id: str) -> bool:
        return bool(self.rules.get(rule_id, {}).get("enabled", False))

    def get(self, rule_id: str) -> dict[str, Any]:
        return self.rules.get(rule_id, {})


def _read(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a mapping at the top level")
    return data


def load(
    path: str = "",
    resolve_after_s: float | None = None,
    guard_path: str = "",
    browser_rules: bool = False,
) -> InsightsConfig:
    """Defaults from the packaged file; `path` overrides per key; `resolve_after_s` wins last."""
    data = _read(DEFAULT_FILE)
    rules = {k: dict(v) for k, v in data["rules"].items()}
    if path:
        extra = _read(Path(path))
        for rule_id, values in (extra.get("rules") or {}).items():
            rules.setdefault(rule_id, {}).update(values or {})
        for key in ("resolve_after_min", "snooze_hours"):
            if key in extra:
                data[key] = extra[key]
    from llmops_server.guard.config import load as load_guard

    guard = load_guard(
        guard_path, browser_rules
    )  # GUARD-* rules live in guard.yaml, same shape as above
    for rule_id, values in guard.pop("rules").items():
        rules[rule_id] = dict(values)
    resolve = float(data["resolve_after_min"]) * 60
    if resolve_after_s is not None:
        resolve = resolve_after_s
    return InsightsConfig(
        rules=rules, resolve_after_s=resolve, snooze_s=data["snooze_hours"] * 3600, guard=guard
    )
