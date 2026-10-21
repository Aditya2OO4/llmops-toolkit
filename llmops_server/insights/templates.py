"""Every sentence a finding shows (docs/INSIGHTS.md Section 2, glossary in docs/PRODUCT_UX.md 8).

No jargon: "failing" not "error rate", "usual" not "baseline", "slowest 1 in 20" not "p95".
Numbers are rounded for people ("8 of every 100", "2.4 times", "about 6.2 s").
"""

from __future__ import annotations

# Evaluator name -> (label, how answers do on it, used as "Answers {phrase} less")
CHECKS = {
    "faithfulness": ("Sticks to the sources", "stick to the sources"),
    "relevance": ("Answers the question", "answer the question"),
    "citation_present": ("Cites its sources", "cite their sources"),
    "valid_json": ("Returns valid data", "return valid data"),
    "recall_at_k": ("Finds the right documents", "find the right documents"),
}

OPEN_STORY = "Open a failed request and read its story"
NEWEST_LOG = "Look at the newest error message in the logs"
AFTER_CHANGE = "Check whether it started after a deploy or prompt change"


def check_label(evaluator: str) -> str:
    return CHECKS.get(evaluator, (evaluator.replace("_", " ").capitalize(), ""))[0]


def per_100(share: float) -> int:
    """Whole "of every 100": never 0 for a share that passed a rule, never 100 while some worked."""
    n = round(share * 100)
    return min(max(n, 1), 99) if 0 < share < 1 else n


def pct(share: float) -> str:
    return f"{share * 100:.1f}%"


def seconds(ms: float) -> str:
    return f"{ms / 1000:.1f} s" if ms >= 100 else f"{ms:.0f} ms"


def money(usd: float) -> str:
    return f"${usd:.2f}" if usd >= 0.01 else f"${usd:.4f}"


def times(ratio: float) -> str:
    return f"{ratio:.1f}"


def minutes(m: float) -> str:
    m = max(int(m), 1)
    return f"{m} minute" if m == 1 else f"{m} minutes"


def failing_route(route: str, share: float, critical: bool) -> tuple[str, str]:
    title = f"{per_100(share)} of every 100 requests to {route} are failing"
    why = (
        f"People using {route} are seeing errors right now."
        if critical
        else f"Some people using {route} are seeing errors."
    )
    return title, why


def new_error(message: str, count: int) -> str:
    short = message if len(message) <= 80 else message[:77].rstrip() + "..."
    return f'A new error appeared {count} times in the last hour: "{short}"'


def slow_route(route: str, slow_ms: float, usual_ms: float) -> str:
    return (
        f"The slowest requests to {route} now take about {seconds(slow_ms)}, "
        f"usually {seconds(usual_ms)}"
    )


def quality_drop(evaluator: str, a: str, b: str, score_a: float, score_b: float) -> str:
    label, phrase = CHECKS.get(evaluator, (check_label(evaluator), ""))
    if phrase:
        return f"Answers {phrase} less since prompt version {b}: {score_a:.0f} to {score_b:.0f}"
    return f"'{label}' dropped since prompt version {b}: {score_a:.0f} to {score_b:.0f}"


def live_drift(evaluator: str, now: float, usual: float) -> str:
    label, phrase = CHECKS.get(evaluator, (check_label(evaluator), ""))
    if phrase:
        return f"Live answers {phrase} less in the last hour: {now:.0f}, usually {usual:.0f}"
    return f"'{label}' on live answers dropped in the last hour: {now:.0f}, usually {usual:.0f}"
