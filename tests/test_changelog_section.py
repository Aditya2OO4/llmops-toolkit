"""GitHub Release notes come from CHANGELOG.md (scripts/changelog_section.py, release.yml)."""

import importlib.util
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "changelog_section.py"
_spec = importlib.util.spec_from_file_location("changelog_section", SCRIPT)
changelog_section = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(changelog_section)

SAMPLE = """# Changelog

## Unreleased

## 0.2.0

### Added
- Login.

## 0.1.0

First release.
"""


def test_section_is_the_text_between_two_headings():
    assert changelog_section.section(SAMPLE, "0.2.0") == "### Added\n- Login."
    assert changelog_section.section(SAMPLE, "0.1.0") == "First release."


def test_missing_or_empty_version_gives_nothing():
    assert changelog_section.section(SAMPLE, "9.9.9") == ""
    assert changelog_section.section(SAMPLE, "Unreleased") == ""


def test_every_released_version_has_notes():
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    for line in text.splitlines():
        if line.startswith("## ") and line[3:4].isdigit():
            assert changelog_section.section(text, line[3:]), line


def test_release_workflow_uses_the_changelog_notes():
    path = ROOT / ".github" / "workflows" / "release.yml"
    steps = yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"]["release"]["steps"]
    run = next(s["run"] for s in steps if "gh release create" in s.get("run", ""))
    assert "scripts/changelog_section.py" in run
    assert "--notes-file" in run and "--generate-notes" not in run
