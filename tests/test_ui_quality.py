"""U6: /api/v1/apps/{app}/quality/versions, /quality/compare and /changes."""

from __future__ import annotations

from llmops_server.api_ui.models_quality import ChangesResponse, QualityCompare, QualityVersions
from tests.insights_helpers import NOW, ai_step, evals, http, llm, send


def scores(ts, run_id, version, values: dict[str, list[float]], mode="offline", traces=None):
    """Eval events: values[evaluator][i] is case q<i>'s score."""
    out = []
    for evaluator, per_case in values.items():
        for i, value in enumerate(per_case):
            event = evals(ts, run_id, version, value, 1, mode=mode)[0]
            event.update(case_id=f"q{i}", evaluator=evaluator, ts=ts + i)
            if traces:
                event["trace_id"] = traces[i]
            out.append(event)
    return out


def seed(client) -> None:
    """v1 then v2: v2 sticks to the sources less (q1 drops 0.9 -> 0.1), answers the same."""
    client.app.state.clock = lambda: NOW
    v1 = {"faithfulness": [0.9, 0.9, 0.9, 0.9], "relevance": [0.8, 0.8, 0.8, 0.8]}
    v2 = {"faithfulness": [0.9, 0.1, 0.8, 0.9], "relevance": [0.8, 0.8, 0.8, 0.82]}
    root = http(NOW - 600)
    step = {**ai_step(root, 500), "attrs": {"llm.prompt": "Who wrote it?", "llm.response": "Bob"}}
    traces = [None, root["trace_id"], None, None]
    send(client, scores(NOW - 3600, "run-a", "v1", v1) + [root, step])
    send(client, scores(NOW - 600, "run-b", "v2", v2, traces=traces))


def test_versions_newest_first_with_scores(client):
    seed(client)
    send(client, scores(NOW - 7200, "run-old", "v1", {"faithfulness": [0.5]}))
    resp = client.get("/api/v1/apps/shop/quality/versions")
    assert resp.headers["cache-control"] == "no-store"
    body = QualityVersions.model_validate(resp.json())
    assert [v.version for v in body.items] == ["v2", "v1"]
    v1 = body.items[1]
    assert (v1.run_id, v1.runs, v1.cases, v1.kind) == ("run-a", 2, 4, "test_run")
    assert v1.score == 85.0  # mean of 0.9 x4 and 0.8 x4, latest run only


def test_test_run_beats_newer_live_sample(client):
    seed(client)
    live = scores(NOW - 60, "online-shop-v2", "v2", {"faithfulness": [0.2, 0.3]}, mode="online")
    send(client, live)
    send(client, scores(NOW - 30, "online-shop-v3", "v3", {"faithfulness": [0.7]}, mode="online"))
    items = {
        v.version: v
        for v in QualityVersions.model_validate(
            client.get("/api/v1/apps/shop/quality/versions").json()
        ).items
    }
    assert items["v2"].run_id == "run-b" and items["v2"].kind == "test_run"
    assert items["v3"].kind == "live_sample" and items["v3"].score == 70.0


def test_compare_defaults_to_newest_two_with_verdicts(client):
    seed(client)
    body = QualityCompare.model_validate(client.get("/api/v1/apps/shop/quality/compare").json())
    assert (body.a.version, body.b.version) == ("v1", "v2")
    assert (body.a.cases, body.b.kind) == (4, "test_run")
    checks = {c.evaluator: c for c in body.checks}
    f = checks["faithfulness"]
    assert (f.label, f.a, f.b, f.change, f.verdict) == (
        "Sticks to the sources",
        90.0,
        67.5,
        -22.5,
        "worse",
    )
    r = checks["relevance"]
    assert (r.label, r.change, r.verdict) == ("Answers the question", 0.5, "same")
    worst = body.worse_cases[0]
    assert (worst.case_id, worst.evaluator, worst.a, worst.b) == ("q1", "faithfulness", 90.0, 10.0)
    assert (worst.input, worst.output) == ("Who wrote it?", "Bob")  # content capture was on
    assert [c.case_id for c in body.worse_cases] == ["q1", "q2"]
    assert body.worse_cases[1].input is None and body.worse_cases[1].trace_id is None


def test_compare_explicit_order_and_better(client):
    seed(client)
    body = client.get("/api/v1/apps/shop/quality/compare?a=v2&b=v1").json()
    assert body["checks"][0]["verdict"] == "better" and body["checks"][0]["change"] == 22.5
    assert body["worse_cases"] == []


def test_compare_needs_two_known_versions(client):
    seed(client)
    for query in ("?a=v1&b=v1", "?a=v9", "?b=nope"):
        resp = client.get(f"/api/v1/apps/shop/quality/compare{query}")
        assert resp.status_code == 404
        assert resp.json()["error"]["code"] == "not_found"
    assert client.get("/api/v1/apps/other/quality/compare").status_code == 404
    assert client.get("/api/v1/apps/other/quality/versions").json()["items"] == []


def test_changes_lists_prompt_versions_in_range(client):
    client.app.state.clock = lambda: NOW
    send(client, [llm(NOW - 7200), llm(NOW - 1800) | {"prompt_version": "v2"}])
    body = ChangesResponse.model_validate(client.get("/api/v1/apps/shop/changes?range=1h").json())
    assert body.env == "test" and body.range == "1h"
    assert [c.label for c in body.items] == ["Prompt version v2 started being used"]
    wide = client.get("/api/v1/apps/shop/changes?range=24h").json()["items"]
    assert [c["label"][15:17] for c in wide] == ["v1", "v2"]
