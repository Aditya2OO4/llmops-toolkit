"""The committed UI build was made from the UI source in the repo (see scripts/ui_static.py)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "ui_static.py"


def load():
    spec = importlib.util.spec_from_file_location("ui_static", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_committed_ui_build_matches_ui_source(capsys):
    ui_static = load()
    if not ui_static.UI.is_dir():
        return  # an installed package without the repo: nothing to compare
    code = ui_static.check()
    assert code == 0, capsys.readouterr().out


def test_manifest_ignores_line_endings_and_tests(tmp_path, monkeypatch):
    ui_static = load()
    ui = tmp_path / "ui"
    (ui / "src").mkdir(parents=True)
    (ui / "index.html").write_bytes(b"<html>\n</html>\n")
    (ui / "src" / "a.ts").write_bytes(b"export const a = 1;\n")
    monkeypatch.setattr(ui_static, "UI", ui)
    before = ui_static.manifest()
    (ui / "index.html").write_bytes(b"<html>\r\n</html>\r\n")  # Windows checkout
    (ui / "src" / "a.test.ts").write_bytes(b"test('x')\n")  # not part of the bundle
    assert ui_static.manifest() == before
    (ui / "src" / "a.ts").write_bytes(b"export const a = 2;\n")
    assert ui_static.manifest() != before


def test_manifest_round_trips_and_names_the_changed_file(tmp_path, monkeypatch, capsys):
    ui_static = load()
    ui = tmp_path / "ui"
    static = tmp_path / "static"
    (ui / "src" / "Sub").mkdir(parents=True)
    static.mkdir()
    (static / "index.html").write_text("x", encoding="utf-8")
    (ui / "src" / "B.ts").write_bytes(b"1\n")
    (ui / "src" / "a.ts").write_bytes(b"2\n")
    (ui / "src" / "Sub" / "c.ts").write_bytes(b"3\n")
    monkeypatch.setattr(ui_static, "UI", ui)
    monkeypatch.setattr(ui_static, "STATIC", static)
    monkeypatch.setattr(ui_static, "MANIFEST", static / "BUILD_SOURCE_MANIFEST")
    entries = ui_static.manifest()
    assert ui_static.parse(ui_static.render(entries)) == entries
    (static / "BUILD_SOURCE_MANIFEST").write_text(ui_static.render(entries), encoding="utf-8")
    assert ui_static.check() == 0
    (ui / "src" / "a.ts").write_bytes(b"changed\n")
    assert ui_static.check() == 1
    assert "changed: ui/src/a.ts" in capsys.readouterr().out
