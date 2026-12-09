"""U3: request and app rules (docs/INSIGHTS.md Section 6): fires, does not fire, below the
minimum sample, no usual value to compare with."""

from __future__ import annotations

from tests.insights_helpers import NOW, ai_step, every, http, log, run_rule, send, task

HISTORY = (NOW - 7200, NOW - 1800)  # normal traffic 2 h to 30 min ago: the "previous 24 hours"
RECENT = (NOW - 600, NOW)  # inside every 15-minute window


def traffic(n: int, failed: int = 0, route: str = "/apply", span=RECENT, dur: float = 40.0):
    return [
        http(ts, route, 500 if i < failed else 200, dur) for i, ts in enumerate(every(*span, n))
    ]


def history(route: str = "/apply", failed: int = 0, dur: float = 40.0):
    return traffic(40, failed, route, HISTORY, dur)


# ERR-001 failing requests on a route


def test_err001_fires_with_critical_wording_at_10_percent(client):
    send(client, history() + traffic(30, failed=6))
    (f,) = run_rule(client, "ERR-001")
    assert (f.subject, f.severity, f.critical) == ("/apply", "action", True)
    assert f.title == "20 of every 100 requests to /apply are failing"
    assert f.numbers["requests"] == 30 and f.numbers["failed_share"] == 0.2
    assert f.links[0]["query"] == {"tab": "failed", "route": "/apply"}
    assert "(20.0%)" in f.how_decided and "previous 24 hours" in f.how_decided


def test_err001_below_10_percent_is_worth_a_look(client):
    send(client, history() + traffic(40, failed=2))
    (f,) = run_rule(client, "ERR-001")
    assert (f.severity, f.critical) == ("look", False)
    assert f.title.startswith("5 of every 100")


def test_err001_quiet_when_nothing_fails(client):
    send(client, history() + traffic(30))
    assert run_rule(client, "ERR-001") == []


def test_err001_needs_3_times_the_usual(client):
    send(client, history(failed=2) + traffic(30, failed=3))  # usual 5%, now 10%: only 2 times
    assert run_rule(client, "ERR-001") == []


def test_err001_below_minimum_sample(client):
    send(client, history() + traffic(19, failed=10))
    assert run_rule(client, "ERR-001") == []


def test_err001_no_usual_value(client):
    send(client, traffic(30, failed=10))  # brand-new app: nothing to compare with
    assert run_rule(client, "ERR-001") == []


def test_err001_one_finding_per_route(client):
    events = history() + history("/search") + traffic(30, 6) + traffic(30, 6, "/search")
    send(client, events)
    assert sorted(f.subject for f in run_rule(client, "ERR-001")) == ["/apply", "/search"]


# ERR-002 new error message


def test_err002_fires_for_a_new_message_ignoring_numbers(client):
    msgs = [log(NOW - 300 + i, f"payment failed for order {17 + i}") for i in range(3)]
    send(client, history() + msgs)
    (f,) = run_rule(client, "ERR-002")
    assert f.severity == "look" and f.numbers["count"] == 3
    assert f.title == 'A new error appeared 3 times in the last hour: "payment failed for order 19"'
    assert "ignored" in f.how_decided


def test_err002_quiet_for_an_old_message(client):
    old = [log(NOW - 3 * 3600, "payment failed for order 1")]
    new = [log(NOW - 300 + i, f"payment failed for order {i}") for i in range(5)]
    send(client, old + new)
    assert run_rule(client, "ERR-002") == []


def test_err002_below_minimum_count_and_not_for_info(client):
    send(client, [log(NOW - 300 + i, "disk full") for i in range(2)])
    send(client, [log(NOW - 200 + i, "just info", level="INFO") for i in range(5)])
    assert run_rule(client, "ERR-002") == []


# SLOW-001 slow route


def test_slow001_fires(client):
    send(client, history("/search", dur=200) + traffic(30, route="/search", dur=3000))
    (f,) = run_rule(client, "SLOW-001")
    assert f.subject == "/search" and f.severity == "look"
    assert f.title.startswith("The slowest requests to /search now take about ")
    assert f.numbers["slow_ms"] >= 2 * f.numbers["usual_slow_ms"] and "approximate" in f.how_decided


def test_slow001_needs_at_least_one_second(client):
    send(client, history("/search", dur=20) + traffic(30, route="/search", dur=400))
    assert run_rule(client, "SLOW-001") == []


def test_slow001_below_minimum_sample_and_no_usual(client):
    send(client, history("/a", dur=200) + traffic(29, route="/a", dur=3000))
    send(client, traffic(40, route="/b", dur=3000))  # /b has no history
    assert run_rule(client, "SLOW-001") == []


def test_slow001_quiet_at_usual_speed(client):
    send(client, history("/search", dur=2000) + traffic(30, route="/search", dur=2000))
    assert run_rule(client, "SLOW-001") == []


# SLOW-002 where the waiting is


def _with_slow_ai(n: int, ai_ms: float) -> list[dict]:
    events = traffic(n - 1, dur=100)
    slow = http(NOW - 120, dur=5000)
    return [*events, slow, ai_step(slow, ai_ms)]


def test_slow002_fires_when_the_ai_is_most_of_the_wait(client):
    send(client, _with_slow_ai(20, 4000))
    (f,) = run_rule(client, "SLOW-002")
    assert f.severity == "fyi" and f.numbers["ai_share"] == 0.8
    assert f.title == "The slowest requests spend 80% of their time waiting for the AI"


def test_slow002_counts_only_ai_time_inside_the_request(client):
    """An online-eval judge joins the trace after the response; it is not waiting time."""
    events = _with_slow_ai(20, 4000)
    slow = events[-2]
    judge = {**ai_step(slow, 3000), "start_ts": slow["start_ts"] + 6}  # the request ended at +5 s
    send(client, [*events, judge])
    (f,) = run_rule(client, "SLOW-002")
    assert f.numbers["ai_share"] == 0.8


def test_slow002_quiet_when_the_ai_is_a_small_part(client):
    send(client, _with_slow_ai(20, 1000))
    assert run_rule(client, "SLOW-002") == []


def test_slow002_below_minimum_sample(client):
    send(client, _with_slow_ai(19, 4900))
    assert run_rule(client, "SLOW-002") == []


# TASK-001 background jobs failing


def test_task001_fires(client):
    jobs = every(*RECENT, 20)
    send(client, [task(ts, "failure" if i < 2 else "success") for i, ts in enumerate(jobs)])
    (f,) = run_rule(client, "TASK-001")
    assert f.title == "10 of every 100 background jobs are failing" and f.numbers["jobs"] == 20


def test_task001_quiet_when_jobs_work(client):
    send(client, [task(ts) for ts in every(*RECENT, 20)] + [task(NOW - 5, "failure")])  # 1 in 21
    assert run_rule(client, "TASK-001") == []


def test_task001_below_minimum_sample(client):
    send(client, [task(NOW - 60 - i, "failure") for i in range(9)])
    assert run_rule(client, "TASK-001") == []


# SILENT-001 app went quiet


def test_silent001_fires_after_10_quiet_minutes(client):
    send(client, traffic(10, span=(NOW - 1800, NOW - 1740)))
    (f,) = run_rule(client, "SILENT-001")
    assert f.severity == "action" and f.title == "shop has sent nothing for 29 minutes"


def test_silent001_quiet_while_data_arrives_and_after_a_day(client):
    send(client, traffic(5, span=(NOW - 300, NOW - 240)))
    assert run_rule(client, "SILENT-001") == []
    assert run_rule(client, "SILENT-001", now=NOW + 25 * 3600) == []  # long gone: no flag
