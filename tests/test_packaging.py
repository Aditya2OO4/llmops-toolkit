"""Packaging guards for the PyPI release (review-1 F-008, F-028)."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYPROJECT = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
CODE_DIRS = ["llmops_toolkit", "llmops_server", "llmops_cli", "scripts", "tests", "examples"]


def test_no_top_level_cli_package():
    # F-008: a top-level `cli` package would shadow (or be shadowed by) any user's own `cli` module.
    assert not (ROOT / "cli").exists()
    assert 'llmops = "llmops_cli.entry:main"' in PYPROJECT
    include = re.search(
        r"\[tool\.setuptools\.packages\.find\]\s*include = \[(.*?)\]", PYPROJECT, re.S
    )
    assert include and '"cli*"' not in include.group(1)


def test_nothing_imports_the_old_cli_package():
    old = re.compile(r"^\s*(from cli[ .]|import cli\b)|-m\", \"cli\.main", re.M)
    hits = [
        str(p.relative_to(ROOT))
        for d in CODE_DIRS
        if (ROOT / d).exists()
        for p in (ROOT / d).rglob("*.py")
        if old.search(p.read_text(encoding="utf-8", errors="ignore"))
    ]
    assert hits == []
