"""GET /api/v1/apps/{app}/code-map (docs/UI_API.md U-2): off by default, reads only inside
LLMOPS_CODE_MAP_ROOT, same sign-in as every /api/v1 route, and joins what ran onto the code."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from llmops_server import ui_auth
from llmops_server.api_ui.models_code_map import CodeMapAnswer
from llmops_server.config import ServerSettings
from llmops_server.main import create_app
from tests.test_ui_map import NOW, llm_event, post, sp

FIX = Path(__file__).resolve().parent / "fixtures" / "codemap"
URL = "/api/v1/apps/shop/code-map"
SHOP = '''
from fastapi import FastAPI
from openai import OpenAI

import llmops_toolkit as lo

app = FastAPI()
client = OpenAI()


@app.get("/items/{item_id}")
def get_item(item_id: int):
    """Show one item."""
    return answer()


@app.get("/never")
def never():
    return {}


@lo.track_llm(provider="openai", model="m")
def answer():
    return client.chat.completions.create(model="m", messages=[])
'''


def get(client, **params) -> tuple[httpx.Response, CodeMapAnswer | None]:
    client.app.state.clock = lambda: NOW
    r = client.get(URL, params={"range": "1h", "env": "test", **params})
    return r, (CodeMapAnswer.model_validate(r.json()) if r.status_code == 200 else None)


def by_label(answer: CodeMapAnswer) -> dict:
    assert answer.map is not None
    return {n.label: n for n in answer.map.nodes}


def test_off_by_default(client):
    r, answer = get(client)
    assert r.status_code == 200 and answer.state == "off" and answer.map is None
    assert answer.unmapped == []


def test_a_missing_root_folder_is_unreadable_not_an_error(client, tmp_path):
    client.app.state.settings.code_map_root = str(tmp_path / "does-not-exist")
    r, answer = get(client)
    assert r.status_code == 200 and answer.state == "unreadable" and answer.map is None
    assert str(tmp_path) not in r.text


@pytest.mark.parametrize(
    "bad", ["..", "../", "a/../..", "a/../../etc", "/etc", "C:/Windows", "a\\..\\..", "./a", "a//b"]
)
def test_dir_outside_the_root_or_not_plain_is_rejected(client, tmp_path, bad):
    (tmp_path / "root" / "a" / "b").mkdir(parents=True)
    client.app.state.settings.code_map_root = str(tmp_path / "root")
    r, _ = get(client, dir=bad)
    assert r.status_code == 400
    assert r.json()["error"]["message"].startswith("`dir` must be a folder inside")


def test_dir_inside_the_root_narrows_the_scan(client, tmp_path):
    shutil.copytree(FIX / "nested_routers", tmp_path / "root")
    client.app.state.settings.code_map_root = str(tmp_path / "root")
    r, answer = get(client, dir="shop/routers")
    assert r.status_code == 200 and answer.map.root == "routers"
    assert {n.label for n in answer.map.nodes} == {
        "GET /lonely/x", "GET /items/{item_id}", "PUT /items/{item_id}",
        "PATCH /items/{item_id}", "POST /",
    }  # fmt: skip
    r, _ = get(client, dir="no/such/folder")
    assert r.status_code == 400


def test_a_link_inside_the_root_that_points_outside_is_rejected(client, tmp_path):
    (tmp_path / "root").mkdir()
    (tmp_path / "outside").mkdir()
    (tmp_path / "outside" / "x.py").write_text("def f():\n    pass\n")
    try:
        os.symlink(tmp_path / "outside", tmp_path / "root" / "escape", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("this machine cannot create symbolic links (Windows without developer mode)")
    client.app.state.settings.code_map_root = str(tmp_path / "root")
    r, _ = get(client, dir="escape")
    assert r.status_code == 400
    r, answer = get(client)  # the whole root: the link is listed as not followed, never read
    assert answer.state == "ok" and answer.map.stats.files_scanned == 0
    assert ("escape", "a folder link was not followed") in [
        (w.file, w.message) for w in answer.map.warnings
    ]


def test_the_answer_never_carries_source_text_beyond_the_first_docstring_line(client, tmp_path):
    shutil.copytree(FIX / "nested_routers", tmp_path / "root")
    client.app.state.settings.code_map_root = str(tmp_path / "root")
    r, answer = get(client)
    assert answer.state == "ok"
    text = r.text
    assert "FUNCTION_BODY_SENTINEL" not in text and "body_secret" not in text
    assert "SECOND_DOC_LINE_SENTINEL" not in text
    assert "sk-abcdefghijklmnopqrstuvwxyz" not in text
    assert "Look up one item. Uses key [redacted] for the lookup." in text
    assert str(tmp_path) not in text and tmp_path.as_posix() not in text
    assert "return {" not in text and "def " not in text  # no code lines at all
    summaries = [n.summary for n in answer.map.nodes]
    assert all("\n" not in s and len(s) <= 300 for s in summaries)


def test_runtime_overlay_a_part_with_numbers_one_never_seen_and_an_unmapped_step(client, tmp_path):
    (tmp_path / "root" / "shop").mkdir(parents=True)
    (tmp_path / "root" / "shop" / "main.py").write_text(SHOP)
    client.app.state.settings.code_map_root = str(tmp_path / "root")
    item = {"http.route": "/items/{item_id}", "http.method": "GET", "http.status": 200,
            "code.function": "shop.main.get_item"}  # fmt: skip
    events = [
        sp(1, "GET /items/{item_id}", "http_server", dur=120.0, **item),
        sp(2, "llm openai/m", "llm", parent=1, dur=80.0, **{"code.function": "shop.main.answer"}),
        llm_event(2, 0.03),
        sp(3, "task cleanup.nightly", "task", trace=2, **{"celery.task": "cleanup.nightly"}),
    ]
    post(client, events)
    r, answer = get(client)
    assert r.status_code == 200 and answer.state == "ok"
    nodes = by_label(answer)
    route = nodes["GET /items/{item_id}"].runtime
    assert route.status == "seen" and route.calls == 1 and route.failed == 0
    assert route.typical_ms is not None and route.slow_ms is not None
    assert nodes["GET /never"].runtime.status == "never_seen"  # the point of the feature
    ai = nodes["openai call in answer"].runtime
    assert ai.status == "seen" and ai.cost_usd == pytest.approx(0.03)
    assert ai.input_tokens == 10 and ai.output_tokens == 5
    assert nodes["answer"].runtime.status == "not_joinable"
    assert [(u.kind, u.title, u.reason) for u in answer.unmapped] == [
        ("task", "cleanup.nightly", "not_found")
    ]
    assert r.headers["cache-control"] == "max-age=15"


def test_the_same_json_as_the_cli_under_map(client, tmp_path):
    shutil.copytree(FIX / "celery_enqueue", tmp_path / "root")
    client.app.state.settings.code_map_root = str(tmp_path / "root")
    r, answer = get(client)
    body = r.json()["map"]
    assert body["schema_version"] == 1 and {"nodes", "edges", "warnings", "stats"} <= set(body)
    assert all(set(e) == {"from", "to", "type"} for e in body["edges"])
    assert json.loads(answer.map.model_dump_json(by_alias=True)) == body


def make(tmp_path, peer, **kw) -> TestClient:
    settings = ServerSettings(
        db_url=f"sqlite:///{tmp_path / 'auth.db'}", loki_url="", api_key="api-key-0123456789abc",
        retention_interval_s=0, insights_interval_s=0, notify_interval_s=0,
        code_map_root=str(FIX / "llm_helper"), **kw,
    )  # fmt: skip
    app = create_app(settings, loki_transport=httpx.MockTransport(lambda r: None))
    return TestClient(app, client=peer, follow_redirects=False)


def test_same_sign_in_rules_as_every_api_route(tmp_path):
    with make(tmp_path, ("203.0.113.7", 50000)) as c:  # no password: this machine only
        assert c.get(URL).status_code == 403
    hashed = ui_auth.hash_password("a long enough password 1")
    with make(tmp_path, ("203.0.113.7", 50000), ui_password_hash=hashed) as c:
        assert c.get(URL).status_code == 401  # a password: everyone signs in first
        login = c.post("/api/v1/auth/login", json={"password": "a long enough password 1"})
        assert login.status_code == 204
        assert c.get(URL).status_code == 200
    with make(tmp_path, ("127.0.0.1", 50000)) as c:
        assert c.get(URL).json()["state"] == "ok"


GOLDEN = sorted(
    (Path(__file__).resolve().parent.parent / "docs" / "ui-api-examples").glob("*.json")
)


def test_golden_code_maps_validate_against_the_server_model():
    """The UI's mock data (docs/ui-api-examples, written by `npm run gen:examples`) is real API."""
    seen = 0
    for path in GOLDEN:
        body = json.loads(path.read_text(encoding="utf-8"))
        for app, answer in (body.get("code_maps") or {}).items():
            parsed = CodeMapAnswer.model_validate(answer)
            assert parsed.app == app and parsed.state == "ok" and parsed.map is not None
            ids = {n.id for n in parsed.map.nodes}
            assert all(e.from_ in ids and e.to in ids for e in parsed.map.edges), path.name
            assert parsed.map.stats.nodes_by_type == {
                t: sum(1 for n in parsed.map.nodes if n.type == t)
                for t in parsed.map.stats.nodes_by_type
            }
            seen += 1
    assert seen >= 1, "run: cd ui && npm run gen:examples"
