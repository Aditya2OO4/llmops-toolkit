"""The CLI for a pip-only user, without the checkout (review-1 F-001, F-028)."""

from __future__ import annotations

import builtins
import os

import pytest
from typer.testing import CliRunner

from llmops_cli import entry, server_cmd
from llmops_cli.main import app as cli_app


@pytest.fixture
def no_checkout(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)  # no .env, no examples/, no docker/
    monkeypatch.delenv("LLMOPS_API_KEY", raising=False)
    monkeypatch.delenv("LLMOPS_BEACON_KEY", raising=False)
    monkeypatch.delenv("LLMOPS_DB_URL", raising=False)
    runs: list[tuple[str, int]] = []
    monkeypatch.setattr(server_cmd, "_run", lambda host, port: runs.append((host, port)))
    return runs


def test_server_listens_on_loopback_and_creates_a_key(no_checkout, tmp_path):
    result = CliRunner().invoke(cli_app, ["server"])
    assert result.exit_code == 0, result.output
    assert no_checkout == [("127.0.0.1", 8765)]
    env = (tmp_path / ".env").read_text(encoding="utf-8")
    key = next(line.split("=", 1)[1] for line in env.splitlines() if line.startswith("LLMOPS_API"))
    assert len(key) >= 20 and os.environ["LLMOPS_API_KEY"] == key
    assert "sqlite" in result.output and key not in result.output


def test_server_keeps_an_existing_key_and_hides_db_password(no_checkout, monkeypatch, tmp_path):
    monkeypatch.setenv("LLMOPS_API_KEY", "already-set-key-123456")
    monkeypatch.setenv("LLMOPS_BEACON_KEY", "already-set-beacon-123456")
    monkeypatch.setenv("LLMOPS_DB_URL", "postgresql+psycopg://llmops:s3cret@127.0.0.1:5432/llmops")
    result = CliRunner().invoke(cli_app, ["server", "--port", "9000"])
    assert result.exit_code == 0, result.output
    assert no_checkout == [("127.0.0.1", 9000)]
    assert not (tmp_path / ".env").exists() and "s3cret" not in result.output


def test_server_adds_missing_keys_to_an_existing_env_file(no_checkout, monkeypatch, tmp_path):
    monkeypatch.delenv("LLMOPS_BEACON_KEY", raising=False)
    (tmp_path / ".env").write_text("LLMOPS_ENV=local\n", encoding="utf-8")
    result = CliRunner().invoke(cli_app, ["server"])
    assert result.exit_code == 0 and no_checkout == [("127.0.0.1", 8765)]
    text = (tmp_path / ".env").read_text(encoding="utf-8")
    assert text.startswith("LLMOPS_ENV=local\n") and "LLMOPS_BEACON_KEY=" in text


def test_demo_without_checkout_says_what_to_do(no_checkout):
    result = CliRunner().invoke(cli_app, ["demo"])
    assert result.exit_code == 1
    assert "checkout" in result.output and "llmops server" in result.output


def test_entry_without_typer_prints_a_hint_not_a_traceback(monkeypatch, capsys):
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "llmops_cli.main":
            raise ModuleNotFoundError("No module named 'typer'", name="typer")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(SystemExit) as exit_info:
        entry.main()
    assert exit_info.value.code == 1
    assert 'pip install "llmops-toolkit[cli]"' in capsys.readouterr().err
