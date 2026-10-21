"""What a rule sees (Ctx) and what it returns (Finding). No SQL and no wording here.

Usual values (docs/INSIGHTS.md Section 1): when the app/env has at least 3 days of history, the
same hour of day on each of the previous 7 days; otherwise the previous 24 hours before the
window. The current window is never part of its own usual value.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import Connection

from llmops_server.insights.config import InsightsConfig

DAY = 86_400.0
HOUR = 3_600.0
RANK = {"fyi": 1, "look": 2, "action": 3}  # critical wording ranks above a plain action


def rank(severity: str, critical: bool = False) -> int:
    return RANK[severity] + (1 if critical else 0)


@dataclass
class Finding:
    rule_id: str
    subject: str  # what the problem is about: a route, an evaluator, "" for the whole app
    severity: str  # action | look | fyi
    title: str
    why_it_matters: str
    what_to_check: list[str]
    numbers: dict[str, float]
    how_decided: str
    links: list[dict[str, Any]] = field(default_factory=list)
    critical: bool = False


@dataclass(frozen=True)
class Usual:
    """Comparison windows. `per_window` turns a sum over them into "per one current window"."""

    windows: list[tuple[float, float]]
    seven_day: bool
    length: float  # length of the current window the comparison is for

    @property
    def words(self) -> str:
        if self.seven_day:
            return "the same hour on the previous 7 days"
        return "the previous 24 hours"

    def per_window(self, total: float, days_with_data: int) -> float:
        """Average amount in one current-window-long slice of the usual period."""
        if self.seven_day:
            hours = (self.windows[0][1] - self.windows[0][0]) / HOUR
            return total / max(days_with_data, 1) * (self.length / HOUR) / hours
        lo, hi = self.windows[0]
        return total * self.length / (hi - lo)


@dataclass
class Ctx:
    conn: Connection
    app: str
    env: str
    now: float
    first_seen: float | None  # first minute with events for this app/env
    last_seen: float | None  # start of the newest minute with events
    cfg: InsightsConfig

    def window(self, minutes: float) -> tuple[float, float]:
        """[start, end) of the last `minutes`, including the current partial minute."""
        end = self.now // 60 * 60 + 60
        return end - minutes * 60, end

    def usual(self, start: float, end: float) -> Usual | None:
        if self.first_seen is None or self.first_seen >= start:
            return None
        length = end - start
        if start - self.first_seen >= 3 * DAY:
            span = max(length, HOUR)
            windows = [(end - k * DAY - span, end - k * DAY) for k in range(1, 8)]
            return Usual(windows=windows, seven_day=True, length=length)
        lo = max(start - DAY, self.first_seen)
        if start - lo < 60:
            return None
        return Usual(windows=[(lo, start)], seven_day=False, length=length)

    def rule(self, rule_id: str) -> dict[str, Any]:
        return self.cfg.get(rule_id)
