"""Code map safety rules (docs/APP_MAP.md Part 2, "Safety"): never runs the scanned code, never
writes, opens only .py files, masks keys in docstrings, returns relative paths only."""

from __future__ import annotations

import ast
import builtins
import os
import shutil
import sys
from pathlib import Path

import pytest

from llmops_server.codemap import scan
from llmops_server.codemap.detect import safe_doc

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures" / "codemap"
CODEMAP = ROOT / "llmops_server" / "codemap"


def test_scanning_never_imports_or_runs_the_scanned_code(tmp_path):
    project = tmp_path / "import_marker"
    shutil.copytree(FIX / "import_marker", project)
    before = set(sys.modules)
    g = scan(tmp_path)
    assert not (project / "MARKER").exists()  # evil.py writes it the moment it is imported
    assert not any("import_marker" in m or m == "evil" for m in set(sys.modules) - before)
    assert {n.function for n in g.nodes} <= {None}  # nothing reaches handler(): no node at all
    assert g.stats.files_scanned == 2


def test_the_marker_fixture_really_writes_when_imported(tmp_path):
    """Proves the test above can fail: running the module does write the marker."""
    project = tmp_path / "import_marker"
    shutil.copytree(FIX / "import_marker", project)
    code = (project / "evil.py").read_text()
    exec(compile(code, str(project / "evil.py"), "exec"), {"__file__": str(project / "evil.py")})
    assert (project / "MARKER").exists()


def test_only_python_files_are_opened_read_only_and_nothing_is_written(tmp_path, monkeypatch):
    shutil.copytree(FIX / "llm_helper", tmp_path / "app")
    for name, text in {
        ".env": "OPENAI_API_KEY=sk-live-should-never-be-read-0123456789",
        "settings.toml": "password = 'hunter2'",
        "config.yaml": "token: abc",
        "secrets.json": "{}",
        "notes.txt": "x",
        "script.py.bak": "x = 1",
    }.items():
        (tmp_path / "app" / name).write_text(text)
    opened: list[tuple[str, str]] = []
    real_open = builtins.open

    def spy_open(file, mode="r", *args, **kwargs):
        opened.append((str(file), mode))
        if any(flag in mode for flag in "wax+"):
            raise AssertionError(f"the code map tried to write {file}")
        return real_open(file, mode, *args, **kwargs)

    def refuse(*_a, **_k):
        raise AssertionError("the code map tried to change a file")

    monkeypatch.setattr(builtins, "open", spy_open)
    changes = [(os, n) for n in ("remove", "unlink", "rename", "replace", "mkdir", "makedirs")]
    for module, name in [*changes, (shutil, "rmtree"), (shutil, "move")]:
        monkeypatch.setattr(module, name, refuse)
    for name in ["write_text", "write_bytes", "unlink", "mkdir", "touch", "rename", "replace"]:
        monkeypatch.setattr(Path, name, refuse)
    g = scan(tmp_path / "app")
    assert opened, "the spy saw nothing: the test would prove nothing"
    assert all(path.endswith(".py") and mode == "rb" for path, mode in opened), opened
    assert {Path(p).name for p, _ in opened} == {"app.py", "helpers.py"}
    assert g.stats.files_scanned == 2


BANNED_BUILTINS = {"exec", "eval", "compile", "__import__", "breakpoint"}
BANNED_METHODS = {"system", "popen", "import_module", "run_path", "run_module", "write_text",
                  "write_bytes", "unlink", "rmtree", "mkdir", "makedirs", "touch", "urlopen",
                  "symlink_to", "chmod"}  # fmt: skip
BANNED_IMPORTS = {"subprocess", "importlib", "runpy", "socket", "httpx", "requests", "urllib",
                  "shutil", "tempfile", "pickle", "ctypes"}  # fmt: skip


@pytest.mark.parametrize("path", sorted(CODEMAP.glob("*.py")), ids=lambda p: p.name)
def test_codemap_source_has_no_way_to_run_write_or_upload(path):
    """A static check of llmops_server/codemap itself: no exec, no writes, no network, and every
    open() is binary read-only. (The spy test above checks the same at run time.)"""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module]
            for name in names:
                assert (name or "").split(".")[0] not in BANNED_IMPORTS, f"{path.name}: {name}"
        if not isinstance(node, ast.Call):
            continue
        f = node.func
        if isinstance(f, ast.Name):
            assert f.id not in BANNED_BUILTINS, f"{path.name}:{node.lineno} calls {f.id}"
        if isinstance(f, ast.Attribute):
            assert f.attr not in BANNED_METHODS, f"{path.name}:{node.lineno} calls {f.attr}"
            owner = f.value.id if isinstance(f.value, ast.Name) else ""
            assert owner != "os" or f.attr in {"walk", "fspath"} or f.attr.startswith("path"), (
                f"{path.name}:{node.lineno} calls os.{f.attr}"
            )
        if isinstance(f, ast.Name) and f.id == "open":
            mode = node.args[1] if len(node.args) > 1 else None
            assert isinstance(mode, ast.Constant) and mode.value == "rb", path.name


def test_docstrings_are_one_line_at_most_200_characters_with_keys_masked():
    assert (
        safe_doc("Uses sk-abcdefghijklmnopqrstuvwxyz0123456789 to call.")
        == "Uses [redacted] to call."
    )
    assert (
        safe_doc("token ghp_abcdefghijklmnopqrstuvwxyz0123456789AB here") == "token [redacted] here"
    )
    assert safe_doc("AKIAABCDEFGHIJKLMNOP and eyJhbGciOiJI.eyJzdWIiOiIx.c2lnbmF0dXJl") == (
        "[redacted] and [redacted]"
    )
    assert safe_doc("mail me: someone@example.com") == "mail me: [redacted]"
    assert safe_doc("bot 123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw x") == "bot [redacted] x"
    assert len(safe_doc("word " * 100) or "") <= 200
    assert safe_doc("Plain words stay as they are.") == "Plain words stay as they are."
    assert safe_doc(None) is None and safe_doc("") is None


def test_the_map_never_contains_source_text_or_absolute_paths(tmp_path):
    shutil.copytree(FIX / "nested_routers", tmp_path / "proj")
    g = scan(tmp_path / "proj")
    text = g.model_dump_json(by_alias=True)
    assert "FUNCTION_BODY_SENTINEL" not in text  # function bodies are never returned
    assert "SECOND_DOC_LINE_SENTINEL" not in text  # only the first docstring line
    assert "sk-abcdefghijklmnopqrstuvwxyz" not in text  # keys in docstrings are masked
    assert "Look up one item. Uses key [redacted] for the lookup." in text
    for absolute in {str(tmp_path), str(tmp_path).replace("\\", "/"), tmp_path.as_posix()}:
        assert absolute not in text
    assert g.root == "proj"
    assert all(not Path(n.file).is_absolute() and "\\" not in n.file for n in g.nodes if n.file)


def _symlink(target: Path, link: Path, is_dir: bool) -> None:
    try:
        os.symlink(target, link, target_is_directory=is_dir)
    except (OSError, NotImplementedError):
        pytest.skip("this machine cannot create symbolic links (Windows without developer mode)")


def test_links_that_point_outside_the_folder_are_not_followed(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    route = "from fastapi import FastAPI\napp = FastAPI()\n@app.get('/{0}')\ndef h():\n    pass\n"
    (outside / "secret_routes.py").write_text(route.format("outside-file"))
    (outside / "pkg").mkdir()
    (outside / "pkg" / "mod.py").write_text(route.format("outside-dir"))
    project = tmp_path / "project"
    project.mkdir()
    (project / "app.py").write_text(route.format("inside"))
    _symlink(outside / "secret_routes.py", project / "linked.py", is_dir=False)
    _symlink(outside / "pkg", project / "linked_dir", is_dir=True)
    g = scan(project)
    assert {n.label for n in g.nodes if n.type == "route"} == {"GET /inside"}
    messages = {(w.file, w.message) for w in g.warnings}
    assert ("linked.py", "a link to a file outside the folder was not followed") in messages
    assert ("linked_dir", "a folder link was not followed") in messages
    assert "outside" not in g.model_dump_json().replace("outside the folder", "")
