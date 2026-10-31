"""Rule registry (docs/INSIGHTS.md Section 3). Each rule: fn(ctx) -> list[Finding].

`requires` is the backend phase that supplies the rule's data. Whether a rule runs is decided by
`enabled` in insights.yaml (rules without data in this repo are shipped disabled).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from llmops_server.insights.model import Ctx, Finding

RuleFn = Callable[[Ctx], list[Finding]]


@dataclass(frozen=True)
class Rule:
    id: str
    requires: int
    fn: RuleFn


RULES: dict[str, Rule] = {}


def rule(rule_id: str, requires: int) -> Callable[[RuleFn], RuleFn]:
    def register(fn: RuleFn) -> RuleFn:
        RULES[rule_id] = Rule(rule_id, requires, fn)
        return fn

    return register


def _never(ctx: Ctx) -> list[Finding]:
    return []


# Registered so they are listed, but their data is not stored (see insights.yaml).
rule("TASK-002", requires=5)(_never)
rule("SETUP-001", requires=2)(_never)

from llmops_server.insights.rules import ai, apps, guard, guard_browser, quality, requests  # noqa: E402,F401
