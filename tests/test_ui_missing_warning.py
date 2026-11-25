"""A server without a built UI says so at start-up, and the committed build is a real one."""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI

from llmops_server.api_ui import spa


def test_missing_ui_build_logs_a_warning(tmp_path, caplog):
    with caplog.at_level(logging.WARNING, logger="llmops_server"):
        spa.install(FastAPI(), tmp_path / "nothing-here")
    assert "Product UI not found" in caplog.text
    assert "LLMOPS_UI_DIR" in caplog.text


def test_present_ui_build_logs_nothing(tmp_path, caplog):
    (tmp_path / "index.html").write_text("<!doctype html>", encoding="utf-8")
    with caplog.at_level(logging.WARNING, logger="llmops_server"):
        spa.install(FastAPI(), tmp_path)
    assert "Product UI not found" not in caplog.text


def test_odd_bytes_in_a_path_never_crash_the_file_lookup(tmp_path):
    (tmp_path / "index.html").write_text("<!doctype html>", encoding="utf-8")
    root = tmp_path.resolve()
    for path in ("/%00../main.py", "/index.html\x00.py", "/a\x00b", "/a?b*c", "/<>|"):
        assert spa._file(root, path) is None


def test_committed_ui_build_ships_with_the_package():
    index = spa.DEFAULT_DIR / "index.html"
    assert index.is_file(), "llmops_server/static must be committed (see .github/workflows/ui.yml)"
    html = index.read_text(encoding="utf-8")
    assets = {p.name for p in (Path(spa.DEFAULT_DIR) / "assets").iterdir()}
    referenced = [a for a in assets if a in html and a.endswith(".js")]
    assert referenced, "index.html does not reference any built script"
