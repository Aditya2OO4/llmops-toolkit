"""Versions: `main` carries the next .dev version; users read the latest release everywhere.

Between releases pyproject.toml says e.g. 0.1.1.dev0 and CHANGELOG.md starts with "## Unreleased".
The release commit drops .dev0 and renames that heading to the version (docs/RELEASE.md section 1).
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# tomllib is 3.11+ and the unit matrix starts at 3.10.
VERSION = re.search(
    r'^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.M
).group(1)
# Files that tell users which version to install.
USER_FACING = ["README.md", "docs/quickstart.md"]
# Files for the owner's release steps: they use X.Y.Z placeholders or name past releases.
RELEASE_FILES = [".github/workflows/release.yml", "docs/RELEASE.md"]
# Three-part versions only; the lookarounds keep IP addresses such as 127.0.0.1 out.
PEP440 = re.compile(r"(?<![\d.])\d+\.\d+\.\d+(?:(?:a|b|rc)\d+|\.dev\d+)?(?![\w.]*\d)")


def _read(rel: str) -> str:
    path = ROOT / rel
    return path.read_text(encoding="utf-8") if path.exists() else ""


def _key(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in v.split(".")[:3])


HEADINGS = [ln.split()[1] for ln in _read("CHANGELOG.md").splitlines() if ln.startswith("## ")]
RELEASED = [h for h in HEADINGS if re.fullmatch(r"\d+\.\d+\.\d+", h)]
LATEST = RELEASED[0]


def test_version_is_final_or_dev_of_the_next_release():
    # Owner decision 2026-12-05: releases are final (no a/b/rc); .dev only on main between them.
    m = re.fullmatch(r"(\d+\.\d+\.\d+)(\.dev\d+)?", VERSION)
    assert m, VERSION
    if m.group(2):
        assert HEADINGS[0] == "Unreleased"
        assert _key(m.group(1)) > _key(LATEST), f"{VERSION} is not after {LATEST}"
    else:
        assert HEADINGS[0] == VERSION, "the release commit renames '## Unreleased' to the version"


def test_changelog_releases_are_newest_first():
    assert [_key(v) for v in RELEASED] == sorted((_key(v) for v in RELEASED), reverse=True)


def test_user_facing_files_name_only_the_latest_release():
    for rel in USER_FACING:
        text = _read(rel)
        # Docker image tags such as postgres:16.4 are two-part and do not match.
        others = {m.group(0) for m in PEP440.finditer(text)} - {LATEST}
        assert others == set(), f"{rel} names {sorted(others)}"


def test_release_files_name_only_released_versions():
    for rel in RELEASE_FILES:
        # Pinned actions carry their own version (`@<sha> # v8.0.2`), not a package version.
        text = re.sub(r"@[0-9a-f]{40} # v[\d.]+", "", _read(rel))
        others = {m.group(0) for m in PEP440.finditer(text)} - set(RELEASED)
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
    # Badges are live images (shields.io, Scorecard); screenshots and the GIF are in docs/img/.
    badges = ("https://img.shields.io/", "https://api.scorecard.dev/")
    images = [src for src in images if not src.startswith(badges)]
    assert images
    for src in images:
        assert src.startswith("docs/img/"), src
        assert (ROOT / src).exists(), src
    release = _read(".github/workflows/release.yml")
    rewrite = next(line for line in release.splitlines() if "docs/img/" in line and "sed" in line)
    assert "raw.githubusercontent.com/${{ github.repository }}/${{ github.ref_name }}" in rewrite
    assert release.index(rewrite) < release.index("python -m build")
