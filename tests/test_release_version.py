"""The release version is one final version, the same wherever users or the release job read it."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# tomllib is 3.11+ and the unit matrix starts at 3.10.
VERSION = re.search(
    r'^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.M
).group(1)
# Files that name the version a user installs or the tag the owner pushes.
USER_FACING = [
    "README.md",
    "docs/quickstart.md",
    ".github/workflows/release.yml",
    "docs/RELEASE.md",
]
# Three-part versions only; the lookarounds keep IP addresses such as 127.0.0.1 out.
PEP440 = re.compile(r"(?<![\d.])\d+\.\d+\.\d+(?:(?:a|b|rc)\d+|\.dev\d+)?(?![\w.]*\d)")


def _read(rel: str) -> str:
    path = ROOT / rel
    return path.read_text(encoding="utf-8") if path.exists() else ""


def test_first_public_release_is_a_final_version():
    # Owner decision 2026-12-05: the first public release is 0.1.0, not a pre-release.
    assert VERSION == "0.1.0"
    assert re.fullmatch(r"\d+\.\d+\.\d+", VERSION)


def test_changelog_heads_with_the_version():
    first = next(line for line in _read("CHANGELOG.md").splitlines() if line.startswith("## "))
    assert first.split()[1] == VERSION


def test_user_facing_files_name_no_other_version():
    for rel in USER_FACING:
        text = _read(rel)
        # Docker image tags such as postgres:16.4 are two-part and do not match.
        others = {m.group(0) for m in PEP440.finditer(text)} - {VERSION}
        assert others == set(), f"{rel} names {sorted(others)}"


def test_install_lines_need_no_pin_or_pre_flag():
    for rel in ("README.md", "docs/quickstart.md"):
        text = _read(rel)
        assert "pip install" in text
        assert "--pre" not in text, rel
        assert "llmops-toolkit==" not in text and "releases/download" not in text, rel


def test_license_is_an_spdx_expression():
    # The TOML-table form is deprecated (setuptools drops it 2027-02-18); PEP 639 forbids the
    # license classifier next to an expression.
    text = _read("pyproject.toml")
    assert re.search(r'^license = "MIT"$', text, re.M)
    assert re.search(r'^license-files = \["LICENSE"\]$', text, re.M)
    assert "License ::" not in text
    assert (ROOT / "LICENSE").exists()


def test_readme_images_show_on_github_and_pypi():
    # Relative paths show on GitHub (also while the repo is private); raw.githubusercontent.com
    # links 404 until it is public. PyPI renders the README without the repo, so release.yml
    # rewrites docs/img/ paths to full links at the tag before building.
    images = re.findall(r"!\[[^\]]*\]\(([^)]+)\)", _read("README.md"))
    # Badges are live images from shields.io; every screenshot and the GIF live in docs/img/.
    images = [src for src in images if not src.startswith("https://img.shields.io/")]
    assert images
    for src in images:
        assert src.startswith("docs/img/"), src
        assert (ROOT / src).exists(), src
    release = _read(".github/workflows/release.yml")
    rewrite = next(line for line in release.splitlines() if "docs/img/" in line and "sed" in line)
    assert "raw.githubusercontent.com/${{ github.repository }}/${{ github.ref_name }}" in rewrite
    assert release.index(rewrite) < release.index("python -m build")
