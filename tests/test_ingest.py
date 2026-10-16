import gzip
import json

from sqlalchemy import text

from llmops_server.db import DbWriter
from tests.conftest import AUTH, make_events, sample


def post(client, body, headers=None, **kw):
    return client.post("/v1/ingest", content=body, headers={**AUTH, **(headers or {})}, **kw)


def count(client, table: str, **where) -> int:
    client.app.state.writer.flush()
    clause = " AND ".join(f"{k} = :{k}" for k in where) or "1=1"
    with client.app.state.engine.connect() as conn:
        return conn.execute(text(f"SELECT count(*) FROM {table} WHERE {clause}"), where).scalar()


def test_auth_401(client):
    assert client.post("/v1/ingest", content=b"[]").status_code == 401
    bad = {"Authorization": "Bearer wrong"}
    assert client.post("/v1/ingest", content=b"[]", headers=bad).status_code == 401
    assert (
        client.post("/v1/ingest", content=b"[]", headers={"Authorization": "test-key"}).status_code
        == 401
    )


def test_400_not_json_or_not_array(client):
    assert post(client, b"not json").status_code == 400
    assert post(client, b'{"a": 1}').status_code == 400
    assert post(client, b"not gzip", {"Content-Encoding": "gzip"}).status_code == 400
    assert post(client, b"[]", {"Content-Encoding": "br"}).status_code == 400


def test_413_too_many_events_and_too_big(client):
    many = json.dumps([{"type": "x"}] * 501).encode()
    assert post(client, many).status_code == 413
    assert post(client, b"[" + b" " * 1_100_000 + b"]").status_code == 413
    bomb = gzip.compress(b"[" + b" " * 3_000_000 + b"]")
    assert len(bomb) < 1_048_576
    assert post(client, bomb, {"Content-Encoding": "gzip"}).status_code == 413


def test_429_when_overloaded(client, monkeypatch):
    monkeypatch.setattr(DbWriter, "overloaded", property(lambda self: True))
    assert post(client, b"[]").status_code == 429


def test_202_all_event_types_land_in_db_metrics_and_loki(client, service, loki_calls):
    events = make_events(service)
    resp = post(client, json.dumps(events).encode())
    assert resp.status_code == 202
    assert resp.json() == {"accepted": 6, "rejected": 0, "errors": []}

    for table in ("spans", "llm_calls", "tasks"):
        assert count(client, table, service=service) == 1, table
    run_id = events[-1]["run_id"]
    assert count(client, "eval_runs", run_id=run_id) == 1
    assert count(client, "eval_scores", run_id=run_id) == 1

    assert (
        sample(
            "llm_tokens_total",
            service=service,
            env="test",
            provider="groq",
            model="llama-3.3-70b",
            direction="input",
        )
        == 812
    )
    assert (
        sample(
            "http_requests_total",
            service=service,
            env="test",
            route="/apply",
            method="POST",
            status_class="2xx",
        )
        == 1
    )
    assert sample("celery_queue_depth", service=service, env="test", queue="default") == 7
    assert (
        sample(
            "llmops_eval_score",
            service=service,
            env="test",
            evaluator="keyword_match",
            prompt_version="v3",
            mode="offline",
        )
        == 0.75
    )

    client.app.state.loki.flush()
    assert len(loki_calls) == 1
    body = json.loads(loki_calls[0].content)
    stream = body["streams"][0]
    assert stream["stream"] == {"service": service, "env": "test", "level": "INFO"}
    assert json.loads(stream["values"][0][1])["trace_id"] == events[2]["trace_id"]


def test_gzip_accepted_and_duplicates_ignored(client, service):
    body = gzip.compress(json.dumps(make_events(service)[:1]).encode())
    for _ in range(2):  # SDK retry sends the same span twice
        assert post(client, body, {"Content-Encoding": "gzip"}).status_code == 202
    assert count(client, "spans", service=service) == 1


def test_partial_rejection_and_rejected_metric(client, service):
    before = sample("llmops_events_rejected_total", reason="unknown_type")
    good = make_events(service)[4]
    bad_type = {"type": "mystery", "service": service, "env": "t"}
    bad_schema = {**good, "depth": -1}
    resp = post(client, json.dumps([good, bad_type, bad_schema, 5]).encode())
    assert resp.status_code == 202
    data = resp.json()
    assert (data["accepted"], data["rejected"]) == (1, 3)
    assert [e["index"] for e in data["errors"]] == [1, 2, 3]
    assert data["errors"][0]["reason"] == "unknown_type"
    assert sample("llmops_events_rejected_total", reason="unknown_type") == before + 1


def test_raw_route_becomes_unknown_and_route_cap(client, service):
    span = make_events(service)[0]
    raw = {**span, "attrs": {**span["attrs"], "http.route": "/items/12345"}}
    assert post(client, json.dumps([raw]).encode()).status_code == 202
    assert (
        sample(
            "http_requests_total",
            service=service,
            env="test",
            route="unknown",
            method="POST",
            status_class="2xx",
        )
        == 1
    )

    events = []
    for i in range(203):
        s = {
            **span,
            "span_id": f"{i:016x}",
            "attrs": {**span["attrs"], "http.route": f"/r{i}/{{id}}"},
        }
        events.append(s)
    assert post(client, json.dumps(events).encode()).status_code == 202
    assert (
        sample(
            "http_requests_total",
            service=service,
            env="test",
            route="other",
            method="POST",
            status_class="2xx",
        )
        == 3
    )


def test_counters_do_not_reset_between_batches(client, service):
    ev = json.dumps([make_events(service)[1]]).encode()
    for _ in range(3):
        post(client, ev)
    assert (
        sample(
            "llm_requests_total",
            service=service,
            env="test",
            provider="groq",
            model="llama-3.3-70b",
            status="ok",
        )
        == 3
    )


def test_llm_error_metrics(client, service):
    ev = {**make_events(service)[1], "error": "rate_limit"}
    post(client, json.dumps([ev]).encode())
    assert (
        sample(
            "llm_errors_total",
            service=service,
            env="test",
            provider="groq",
            model="llama-3.3-70b",
            error_type="rate_limit",
        )
        == 1
    )
    assert (
        sample(
            "llm_requests_total",
            service=service,
            env="test",
            provider="groq",
            model="llama-3.3-70b",
            status="error",
        )
        == 1
    )


def test_metrics_endpoint_exposes_contract_names(client, service):
    post(client, json.dumps(make_events(service)).encode())
    text_ = client.get("/metrics").text
    for name in (
        "llm_tokens_total",
        "http_requests_total",
        "llmops_events_ingested_total",
        "llmops_server_up",
        "celery_queue_depth",
        "llmops_eval_pass_rate",
    ):
        assert name in text_
