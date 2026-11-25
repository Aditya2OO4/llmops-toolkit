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


def test_hash_ignores_line_endings_and_tests(tmp_path, monkeypatch):
    ui_static = load()
    ui = tmp_path / "ui"
    (ui / "src").mkdir(parents=True)
    (ui / "index.html").write_bytes(b"<html>\n</html>\n")
    (ui / "src" / "a.ts").write_bytes(b"export const a = 1;\n")
    monkeypatch.setattr(ui_static, "UI", ui)
    before = ui_static.source_hash()
    (ui / "index.html").write_bytes(b"<html>\r\n</html>\r\n")  # Windows checkout
    (ui / "src" / "a.test.ts").write_bytes(b"test('x')\n")  # not part of the bundle
    assert ui_static.source_hash() == before
    (ui / "src" / "a.ts").write_bytes(b"export const a = 2;\n")
    assert ui_static.source_hash() != before
