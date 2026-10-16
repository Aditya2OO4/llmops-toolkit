from llmops_server.metrics import observe
from llmops_server.registry import cap, clean_route
from llmops_server.schemas import parse_event
from tests.conftest import make_events, sample


def test_clean_route():
    assert clean_route("/items/{id}") == "/items/{id}"
    assert clean_route("/") == "/"
    for raw in (
        "/items/123",
        "items",
        "/a?b=1",
        "/u/550e8400-e29b-41d4-a716-446655440000",
        "/t/4bf92f3577b34da6a3ce929d0e0e4736",
    ):
        assert clean_route(raw) == "unknown", raw


def test_cap_collapses_extras_per_service():
    values = [cap("capsvc", "model", f"m{i}", 100) for i in range(102)]
    assert values[:100] == [f"m{i}" for i in range(100)]
    assert values[100:] == ["other", "other"]
    assert cap("capsvc", "model", "m3", 100) == "m3"  # already-seen values stay
    assert cap("othersvc", "model", "fresh", 100) == "fresh"  # per service


def _eval(service, run_id, value, passed, mode="offline", ts=1760000000.0):
    ev = next(e for e in make_events(service) if e["type"] == "eval")
    ev.update(run_id=run_id, value=value, passed=passed, mode=mode, ts=ts)
    return parse_event(ev)


def test_offline_eval_gauge_is_mean_of_latest_run(service):
    labels = dict(
        service=service, env="test", evaluator="keyword_match", prompt_version="v3", mode="offline"
    )
    observe(_eval(service, "r1", 1.0, True))
    observe(_eval(service, "r1", 0.0, False))
    assert sample("llmops_eval_score", **labels) == 0.5
    assert sample("llmops_eval_pass_rate", **labels) == 0.5
    observe(_eval(service, "r2", 0.8, True))  # new run replaces the old mean
    assert sample("llmops_eval_score", **labels) == 0.8


def test_online_eval_gauge_uses_15_minute_window(service):
    labels = dict(
        service=service, env="test", evaluator="keyword_match", prompt_version="v3", mode="online"
    )
    observe(_eval(service, "o", 0.0, False, "online", ts=1000.0))
    observe(_eval(service, "o", 1.0, True, "online", ts=1000.0 + 1000))  # first falls out (>900 s)
    assert sample("llmops_eval_score", **labels) == 1.0
