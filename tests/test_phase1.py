from fastapi.testclient import TestClient
from typer.testing import CliRunner

from llmops_cli import main as cli_main
from llmops_cli import stack
from llmops_server.main import app


def test_healthz_and_metrics():
    c = TestClient(app, client=("127.0.0.1", 50000))
    assert c.get("/healthz").json() == {"status": "ok"}
    assert "llmops_server_up 1.0" in c.get("/metrics").text


def test_cli_up_down_invoke_compose(monkeypatch, tmp_path):
    calls = []
    monkeypatch.chdir(tmp_path)  # `up` writes .env on first run
    (tmp_path / "docker").mkdir()
    (tmp_path / "docker" / "docker-compose.yml").write_text("services: {}")
    monkeypatch.setattr(stack.subprocess, "call", lambda cmd, **kw: calls.append(cmd) or 0)
    r = CliRunner()
    assert r.invoke(cli_main.app, ["up"]).exit_code == 0
    assert r.invoke(cli_main.app, ["down", "-v"]).exit_code == 0
    assert "up" in calls[0] and "--wait" in calls[0]
    assert calls[1][-2:] == ["down", "-v"] and "--profile" in calls[1]
    assert r.invoke(cli_main.app, ["up", "--demo"]).exit_code == 0
    assert calls[2][calls[2].index("--profile") + 1] == "demo"
