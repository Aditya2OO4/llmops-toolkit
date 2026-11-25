"""U0: /api/v1 read API, error shape, UI serving that does not shadow old routes, contract files."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from llmops_server.api_ui import spa
from llmops_server.api_ui.advanced import Advanced
from llmops_server.api_ui.models import (
    AppsResponse,
    ErrorResponse,
    InsightsResponse,
    SetupStatus,
    Summary,
)
from llmops_server.api_ui.models_ai import AiUsage, Series
from llmops_server.api_ui.models_quality import QualityCompare, QualityVersions
from llmops_server.api_ui.models_requests import RequestRow, RequestStory
from llmops_server.config import ServerSettings
from llmops_server.insights.templates import check_label
from llmops_server.main import create_app
from tests.conftest import API_KEY, AUTH, make_events
from tests.test_ui_rollups import T0, http_span, post

ROOT = Path(__file__).resolve().parent.parent
NOW = T0 + 120  # two minutes after the seeded events


@pytest.fixture
def api(client):
    client.app.state.clock = lambda: NOW
    return client


def test_empty_database(api):
    assert api.get("/api/v1/apps").json() == {"items": [], "next_cursor": None}
    setup = SetupStatus.model_validate(api.get("/api/v1/setup/status").json())
    assert setup.events_total == 0 and setup.first_event_at is None and setup.apps_seen == []
    assert setup.api_key == API_KEY and setup.api_key_hint == "set"  # short keys: no hint
    summary = Summary.model_validate(api.get("/api/v1/apps/nobody/summary").json())
    assert summary.verdict.level == "no_data" and summary.requests_total == 0
    assert len(summary.pulse.minutes) == 60 and summary.pulse.summary.silent == 60


def test_apps_setup_and_summary_after_traffic(api):
    events = make_events("shop") + [http_span(i, 500 if i == 2 else 200) for i in range(1, 11)]
    post(api, events)
    resp = api.get("/api/v1/apps")
    assert resp.headers["cache-control"] == "no-store"
    (item,) = AppsResponse.model_validate(resp.json()).items
    assert (item.app, item.env, item.state) == ("shop", "test", "ok")

    setup = SetupStatus.model_validate(api.get("/api/v1/setup/status").json())
    assert setup.events_total == 15 and setup.apps_seen == ["shop"]

    s = Summary.model_validate(api.get("/api/v1/apps/shop/summary?range=1h").json())
    assert (s.app, s.env, s.range, s.verdict.level) == ("shop", "test", "1h", "ok")
    assert s.requests_total == 11
    assert s.vitals.reliability.ok_ratio == pytest.approx(10 / 11)
    assert s.vitals.speed.approx and 25 <= s.vitals.speed.typical_ms <= 500
    assert s.vitals.speed.usual_typical_ms is None  # no history yet: no fake comparison
    assert s.vitals.ai_spend.calls == 1 and s.vitals.ai_spend.cost_usd == pytest.approx(0.00041)
    assert s.vitals.quality.score == 75 and s.vitals.quality.kind == "test_run"
    assert s.pulse.summary.failing == 1 and s.pulse.summary.silent == 59  # one busy minute
    assert sum(m.requests for m in s.pulse.minutes) == 11
    assert [c.label for c in s.changes] == ["Prompt version v3 started being used"]
    assert s.insights == []


def test_key_hint():
    from llmops_server.api_ui.router import _hint

    assert _hint("dev-0123456789me") == "dev-...me" and _hint("") is None


def test_silent_verdict(api):
    post(api, [http_span(1)])
    api.app.state.clock = lambda: NOW + 3600
    s = api.get("/api/v1/apps/shop/summary").json()
    assert s["verdict"]["level"] == "silent" and s["verdict"]["silent_minutes"] >= 60
    assert api.get("/api/v1/apps").json()["items"][0]["state"] == "silent"


def test_errors_are_plain_sentences(api):
    bad = api.get("/api/v1/apps/shop/summary?range=2y")
    assert bad.status_code == 400
    err = ErrorResponse.model_validate(bad.json()).error
    assert err.code == "bad_request" and "range" in err.message
    missing = api.get("/api/v1/nothing-here")
    assert missing.status_code == 404
    assert ErrorResponse.model_validate(missing.json()).error.code == "not_found"


def test_no_ui_build_keeps_old_behaviour(tmp_path):
    settings = ServerSettings(
        db_url=f"sqlite:///{tmp_path / 'none.db'}",
        api_key=API_KEY,
        retention_interval_s=0,
        ui_dir=str(tmp_path / "no-build"),
    )
    app = create_app(settings, loki_transport=httpx.MockTransport(lambda r: httpx.Response(204)))
    with TestClient(app, client=("127.0.0.1", 50000)) as c:
        assert c.get("/").status_code == 404  # same as before U0 when the UI is not built
        assert c.get("/healthz").json() == {"status": "ok"}


@pytest.fixture
def with_ui(tmp_path):
    ui = tmp_path / "ui"
    (ui / "assets").mkdir(parents=True)
    (ui / "index.html").write_text("<!doctype html><div id=root></div>", encoding="utf-8")
    (ui / "assets" / "app-1a2b.js").write_text("console.log(1)", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("nope", encoding="utf-8")
    settings = ServerSettings(
        db_url=f"sqlite:///{tmp_path / 'ui.db'}",
        api_key=API_KEY,
        retention_interval_s=0,
        ui_dir=str(ui),
    )
    app = create_app(settings, loki_transport=httpx.MockTransport(lambda r: httpx.Response(204)))
    with TestClient(app, client=("127.0.0.1", 50000)) as c:
        yield c


def test_ui_is_served_with_spa_fallback(with_ui):
    for path in ("/", "/apps/shop", "/requests/abc", "/setup"):
        r = with_ui.get(path)
        assert r.status_code == 200 and "id=root" in r.text, path
        assert "default-src 'self'" in r.headers["content-security-policy"]
    asset = with_ui.get("/assets/app-1a2b.js")
    assert asset.status_code == 200 and "immutable" in asset.headers["cache-control"]
    assert "nope" not in with_ui.get("/../secret.txt").text


def test_ui_never_shadows_existing_routes(with_ui):
    assert with_ui.get("/healthz").json() == {"status": "ok"}
    assert "llmops_events_received_total" in with_ui.get("/metrics").text or with_ui.get(
        "/metrics"
    ).headers["content-type"].startswith("text/plain")
    assert with_ui.get("/v1/ingest").status_code == 405  # POST-only route, as before
    assert with_ui.get("/v1/services", headers=AUTH).status_code == 200
    trace = with_ui.get("/ui/traces/" + "0" * 32)
    assert trace.status_code == 404 and "id=root" not in trace.text
    assert with_ui.get("/docs").status_code == 200
    assert with_ui.get("/openapi.json").json()["info"]["title"] == "llmops-server"
    assert with_ui.get("/api/v1/nope").json()["error"]["code"] == "not_found"
    assert with_ui.get("/v1/unknown").status_code == 404
    assert "id=root" not in with_ui.get("/v1/unknown").text
    assert with_ui.post("/somewhere").status_code in (404, 405)


@pytest.mark.parametrize("path", ["/v1", "/v1/x", "/api", "/metrics", "/ui/x", "/docs/x"])
def test_excluded_prefixes(path):
    assert spa.excluded(path)
    assert not spa.excluded("/apps/v1") and not spa.excluded("/uix")


def test_committed_openapi_is_up_to_date():
    sys.path.insert(0, str(ROOT / "scripts"))
    import export_ui_openapi

    committed = json.loads((ROOT / "docs" / "ui-api" / "openapi.json").read_text(encoding="utf-8"))
    current = export_ui_openapi.schema()
    for doc in (committed, current):
        doc.pop("openapi", None)  # the spec version string depends on the FastAPI release
    assert committed == current, "run: python scripts/export_ui_openapi.py"


EXAMPLES = sorted((ROOT / "docs" / "ui-api-examples").glob("*.json"))


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
def test_golden_examples_match_the_models(path):
    """The UI's mock scenarios are written to these files; the server models must accept them."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if "error" in data:
        ErrorResponse.model_validate(data)
        return
    AppsResponse.model_validate(data["apps"])
    SetupStatus.model_validate(data["setup"])
    advanced = Advanced.model_validate(data["advanced"])
    grafana_ok = any(c.name == "grafana" and c.state == "ok" for c in advanced.components)
    assert grafana_ok == any(link.kind == "grafana" for link in advanced.links)
    for summary in data["summaries"].values():
        Summary.model_validate(summary)
    assert set(data["insights"]) <= set(data["summaries"])
    for lists in data["insights"].values():
        for status in ("open", "resolved"):
            for item in InsightsResponse.model_validate({"items": lists[status]}).items:
                assert item.status == status
    for app, rows in data["requests"].items():
        for row in rows:
            RequestRow.model_validate(row)
            story = RequestStory.model_validate(data["stories"][row["trace_id"]])
            assert story.app == app and story.total_ms == row["duration_ms"]
    for app, fx in data["ai"].items():
        ai = AiUsage.model_validate(fx["ai"])
        assert ai.app == app
        assert sum(g.cost_usd for g in ai.by_model) == pytest.approx(ai.spend.cost_usd, rel=1e-3)
        for rng, series in fx["series"].items():
            s = Series.model_validate(series)
            if rng == "24h":  # the chart adds up to the spend on screen
                assert sum(v for _, v in s.points) == pytest.approx(ai.spend.cost_usd, rel=1e-3)
    for app, fx in data["quality"].items():
        items = QualityVersions.model_validate(fx["versions"]).items
        vital = data["summaries"][app]["vitals"]["quality"]  # Overview reads the same numbers
        assert (vital["version"], vital["score"]) == (items[0].version, items[0].score)
        for key, raw in fx["compare"].items():
            c = QualityCompare.model_validate(raw)
            assert key == f"{c.a.version}|{c.b.version}"
            for check in c.checks:
                assert check.label == check_label(check.evaluator)
                assert check.change == pytest.approx(check.b - check.a, abs=0.05)
                assert check.verdict == (
                    "same" if abs(check.change) <= 2 else "better" if check.change > 0 else "worse"
                )


def test_every_scenario_has_a_golden_example():
    names = {p.stem for p in EXAMPLES}
    expected = {"healthy", "degraded", "cost-spike", "quality-regression", "silent", "empty"}
    assert expected | {"error"} <= names
