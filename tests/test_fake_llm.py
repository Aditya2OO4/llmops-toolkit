import json
import time

import pytest
from fastapi.testclient import TestClient

from examples.fake_llm import app as fake


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(fake, "FIRST_TOKEN_DELAY_S", 0)
    monkeypatch.setattr(fake, "TOKEN_DELAY_S", 0)
    return TestClient(fake.app)


def post(client, content, **extra):
    body = {"model": "fake-model", "messages": [{"role": "user", "content": content}], **extra}
    return client.post("/v1/chat/completions", json=body)


def test_non_streaming_usage_is_deterministic(client):
    data = post(client, "one two three").json()
    assert data["usage"] == {"prompt_tokens": 3, "completion_tokens": 5, "total_tokens": 8}
    assert data["choices"][0]["message"]["content"] == "this is a fake reply"


def test_rate_limit_and_bad_json(client):
    r = post(client, "[429] hi")
    assert r.status_code == 429 and r.headers["retry-after"] == "1"
    bad = post(client, "[badjson] hi")
    assert bad.status_code == 200
    with pytest.raises(json.JSONDecodeError):
        bad.json()


def test_timeout_marker_sleeps(client, monkeypatch):
    monkeypatch.setattr(fake, "TIMEOUT_SLEEP_S", 0.2)
    t0 = time.monotonic()
    assert post(client, "[timeout] hi").status_code == 200
    assert time.monotonic() - t0 >= 0.2


def test_stream_with_and_without_usage_chunk(client):
    def events(**extra):
        text = post(client, "a b", stream=True, **extra).text
        return [e[6:] for e in text.split("\n\n") if e.startswith("data: ")]

    with_usage = events(stream_options={"include_usage": True})
    assert with_usage[-1] == "[DONE]"
    last = json.loads(with_usage[-2])
    assert last["choices"] == [] and last["usage"]["prompt_tokens"] == 2
    words = [json.loads(e)["choices"][0]["delta"].get("content") for e in with_usage[1:-3]]
    assert "".join(w for w in words if w).strip() == "this is a fake reply"
    assert not any("usage" in json.loads(e) for e in events() if e != "[DONE]")


def judge(client, content):
    body = {"model": "fake-judge", "messages": [{"role": "user", "content": content}]}
    data = client.post("/v1/chat/completions", json=body).json()
    assert data["usage"]["completion_tokens"] > 0
    return json.loads(data["choices"][0]["message"]["content"])


def test_judge_model_scores_by_overlap(client):
    q = "<question>What is RAG?</question>"
    ctx = q + "<context>RAG combines retrieval and generation</context>"
    good = judge(client, ctx + "<answer>RAG combines retrieval and generation [1]</answer>")
    assert good["score"] == 5 and good["reason"].startswith("fake judge")
    assert judge(client, ctx + "<answer>no clue whatsoever</answer>")["score"] == 1
    assert judge(client, q + "<answer>RAG is neat</answer>")["score"] == 5  # relevance
    assert post(client, ctx).json()["choices"][0]["message"]["content"] == fake.REPLY
