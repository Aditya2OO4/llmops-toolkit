import logging

from typer.testing import CliRunner

import llmops_toolkit as lo
from llmops_cli.main import app


def test_defaults(monkeypatch):
    for k in ("SERVICE", "ENV", "URL"):
        monkeypatch.delenv(f"LLMOPS_{k}", raising=False)
    s = lo.init()
    assert s.url == "http://localhost:8765"
    assert s.capture_content is False


def test_env_override(monkeypatch):
    monkeypatch.setenv("LLMOPS_URL", "https://obs.example.com")
    assert lo.init(service="job-hunter").url == "https://obs.example.com"
    assert lo.get_settings().service == "job-hunter"


def test_init_never_raises_and_warns_once(monkeypatch, caplog):
    monkeypatch.setenv("LLMOPS_ONLINE_EVAL_SAMPLE", "not-a-number")
    with caplog.at_level(logging.WARNING, logger="llmops_toolkit"):
        s = lo.init(service="Bad Service!")
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert s.url == "http://localhost:8765"


def test_cli_version():
    result = CliRunner().invoke(app, ["version"])
    assert result.exit_code == 0
    assert result.stdout.strip() == lo.__version__
