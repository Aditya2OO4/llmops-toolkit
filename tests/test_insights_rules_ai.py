"""U3: AI and quality rules (docs/INSIGHTS.md Section 6): fires, does not fire, below the
minimum sample, no usual value to compare with."""

from __future__ import annotations

from tests.insights_helpers import NOW, evals, every, http, llm, run_rule, send

DAY = 86_400
RECENT = (NOW - 600, NOW)


def calls(n: int, span=RECENT, **kw) -> list[dict]:
    return [llm(ts, **kw) for ts in every(*span, n)]


# LLM-001 rate limits / LLM-002 timeouts


def test_llm001_fires_for_rate_limits(client):
    send(client, calls(18) + calls(2, error="rate_limit"))
    (f,) = run_rule(client, "LLM-001")
    assert f.severity == "look" and f.numbers == {"share": 0.1, "calls": 20, "window_min": 15}
    assert f.title == "10 of every 100 AI calls are turned away by the AI provider's rate limit"
    assert run_rule(client, "LLM-002") == []


def test_llm002_fires_for_timeouts(client):
    send(client, calls(19) + calls(1, error="timeout"))
    (f,) = run_rule(client, "LLM-002")
    assert f.title == "5 of every 100 AI calls run out of time before the AI answers"


def test_llm_rules_quiet_and_below_minimum(client):
    send(client, calls(20))
    assert run_rule(client, "LLM-001") == [] and run_rule(client, "LLM-002") == []
    send(client, calls(9, span=(NOW - 3 * 3600, NOW - 3600), error="timeout"))  # outside window
    assert run_rule(client, "LLM-002") == []


def test_llm001_below_minimum_sample(client):
    send(client, calls(9, error="rate_limit"))
    assert run_rule(client, "LLM-001") == []


# COST-001 spend spike


def test_cost001_fires_against_the_previous_24_hours(client):
    send(client, calls(120, span=(NOW - 10_800, NOW - 3600), cost=0.005))  # about $0.30 an hour
    send(client, calls(20, cost=0.05))  # $1.00 in the last hour
    (f,) = run_rule(client, "COST-001")
    assert f.title == "Your AI spend is 3.4 times higher than usual"
    assert f.numbers["cost_usd"] == 1.0 and f.numbers["usual_cost_usd"] == 0.2975
    assert (
        "previous 24 hours" in f.how_decided
        and "about $24.00 instead of the usual $7.14" in f.why_it_matters
    )


def test_cost001_fires_against_the_same_hour_last_week(client):
    send(client, [http(NOW - 4 * DAY - 5 * 3600)])  # 4 days of history: compare by hour of day
    send(client, calls(10, span=(NOW - DAY - 3000, NOW - DAY), cost=0.02))  # $0.20 yesterday
    send(client, calls(20, cost=0.05))
    (f,) = run_rule(client, "COST-001")
    assert (
        f.numbers["usual_cost_usd"] == 0.2 and "same hour on the previous 7 days" in f.how_decided
    )


def test_cost001_needs_50_cents_more(client):
    send(client, calls(120, span=(NOW - 10_800, NOW - 3600), cost=0.005))
    send(client, calls(20, cost=0.03))  # $0.60: twice the usual but only $0.30 more
    assert run_rule(client, "COST-001") == []


def test_cost001_no_usual_value(client):
    send(client, calls(20, cost=0.5))
    assert run_rule(client, "COST-001") == []


# COST-002 prompt got bigger


def test_cost002_fires(client):
    send(client, calls(10, span=(NOW - 7200, NOW - 3600), tokens=1000) + calls(10, tokens=1500))
    (f,) = run_rule(client, "COST-002")
    assert f.severity == "fyi"
    assert f.title == (
        "Prompts got 50% longer: the AI now reads about 1,500 tokens per call, up from 1,000"
    )


def test_cost002_quiet_and_below_minimum(client):
    send(client, calls(10, span=(NOW - 7200, NOW - 3600), tokens=1000) + calls(10, tokens=1200))
    assert run_rule(client, "COST-002") == []
    send(client, calls(9, span=(NOW - 7200, NOW - 3600), tokens=1000, app="b"))
    send(client, calls(10, tokens=5000, app="b"))
    assert run_rule(client, "COST-002", app="b") == []


def test_cost002_no_usual_value(client):
    send(client, calls(10, tokens=5000))
    assert run_rule(client, "COST-002") == []


# QUAL-001 quality dropped between prompt versions


def test_qual001_fires(client):
    send(client, evals(NOW - 2 * DAY, "r3", "v3", 0.9, 20) + evals(NOW - DAY, "r4", "v4", 0.8, 20))
    (f,) = run_rule(client, "QUAL-001")
    assert f.severity == "action" and f.subject == "faithfulness:v3:v4"
    assert f.title == "Answers stick to the sources less since prompt version v4: 90 to 80"
    assert f.links[0]["query"] == {"a": "v3", "b": "v4"} and "0.10 lower" in f.how_decided


def test_qual001_quiet_for_a_small_drop_or_an_improvement(client):
    send(client, evals(NOW - 2 * DAY, "r3", "v3", 0.9, 20) + evals(NOW - DAY, "r4", "v4", 0.87, 20))
    assert run_rule(client, "QUAL-001") == []
    send(client, evals(NOW - 100, "r5", "v5", 0.95, 20))
    assert run_rule(client, "QUAL-001") == []


def test_qual001_below_minimum_and_single_version(client):
    send(client, evals(NOW - 2 * DAY, "r3", "v3", 0.9, 20))
    assert run_rule(client, "QUAL-001") == []  # nothing to compare with
    send(client, evals(NOW - DAY, "r4", "v4", 0.5, 19))
    assert run_rule(client, "QUAL-001") == []


# QUAL-002 live quality drifting


def test_qual002_fires(client):
    week = evals(NOW - 2 * DAY, "o1", "v1", 0.9, 20, mode="online")
    send(client, week + evals(NOW - 1200, "o2", "v1", 0.75, 20, mode="online"))
    (f,) = run_rule(client, "QUAL-002")
    assert f.title == "Live answers stick to the sources less in the last hour: 75, usually 90"


def test_qual002_quiet_below_minimum_and_without_usual(client):
    send(client, evals(NOW - 1200, "o2", "v1", 0.5, 20, mode="online"))
    assert run_rule(client, "QUAL-002") == []  # no 7-day history yet
    send(client, evals(NOW - 2 * DAY, "o1", "v1", 0.9, 19, mode="online"))
    assert run_rule(client, "QUAL-002") == []  # history below 20 samples
    send(client, evals(NOW - 3 * DAY, "o0", "v1", 0.52, 20, mode="online", app="x"))
    send(client, evals(NOW - 1200, "o3", "v1", 0.5, 20, mode="online", app="x"))
    assert run_rule(client, "QUAL-002", app="x") == []  # 0.02 lower: not a drop
