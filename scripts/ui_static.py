"""Keep the committed UI build (llmops_server/static) in step with the UI source (ui/).

    python scripts/ui_static.py build   # npm run build, copy ui/dist to static, write the manifest
    python scripts/ui_static.py check   # exit 1 when ui/ changed since the last build

A build is not byte-identical across machines (Node version, operating system), so the
check does not compare built files. It compares the UI *source*: the build writes a manifest
(one line per source file: hash of its content with line endings normalised, then its path)
and `check` recomputes it and names the files that differ. Files are matched by path, so the
operating system's sort order or path style cannot matter. Standard library only: CI runs it
before any Python packages are installed.
"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UI = ROOT / "ui"
STATIC = ROOT / "llmops_server" / "static"
MANIFEST = STATIC / "BUILD_SOURCE_MANIFEST"
# What the build reads. Tests, e2e specs, screenshots and node_modules do not change it.
TOP_FILES = ("index.html", "package.json", "package-lock.json", "vite.config.ts", "tsconfig.json")
TREES = ("src", "public")


def _is_test(path: Path) -> bool:
    return ".test." in path.name or "__snapshots__" in path.parts


def source_files() -> list[Path]:
    files = [UI / name for name in TOP_FILES if (UI / name).is_file()]
    for tree in TREES:
        base = UI / tree
        if base.is_dir():
            files += [p for p in base.rglob("*") if p.is_file() and not _is_test(p)]
    return files


def manifest() -> dict[str, str]:
    """{path relative to ui/ with forward slashes: sha256 of the content, CRLF read as LF}."""
    out: dict[str, str] = {}
    for path in source_files():
        content = path.read_bytes().replace(b"\r\n", b"\n")
        out[path.relative_to(UI).as_posix()] = hashlib.sha256(content).hexdigest()
    return out


def render(entries: dict[str, str]) -> str:
    return "".join(f"{digest}  {name}\n" for name, digest in sorted(entries.items()))


def parse(text: str) -> dict[str, str]:
    pairs = (line.split("  ", 1) for line in text.splitlines() if line.strip())
    return {name.strip(): digest for digest, name in pairs}


def build() -> int:
    npm = shutil.which("npm")
    if npm is None:
        print("npm not found: install Node 20 or newer")
        return 1
    if subprocess.run([npm, "run", "build"], cwd=UI).returncode != 0:
        return 1
    shutil.rmtree(STATIC, ignore_errors=True)
    shutil.copytree(UI / "dist", STATIC)
    entries = manifest()
    MANIFEST.write_text(render(entries), encoding="utf-8", newline="\n")
    print(f"llmops_server/static rebuilt from {len(entries)} files in ui/")
    return 0


def check() -> int:
    if not (STATIC / "index.html").is_file() or not MANIFEST.is_file():
        print(
            "llmops_server/static has no build or manifest. Run: python scripts/ui_static.py build"
        )
        return 1
    built = parse(MANIFEST.read_text(encoding="utf-8"))
    now = manifest()
    changed = sorted(n for n in built.keys() & now.keys() if built[n] != now[n])
    added = sorted(now.keys() - built.keys())
    removed = sorted(built.keys() - now.keys())
    if not (changed or added or removed):
        print(f"llmops_server/static matches ui/ ({len(now)} source files)")
        return 0
    print("::error::llmops_server/static is stale: ui/ changed since the last build")
    for label, names in (("changed", changed), ("added", added), ("removed", removed)):
        for name in names[:20]:
            print(f"  {label}: ui/{name}")
    print("Run: python scripts/ui_static.py build   (then commit llmops_server/static)")
    return 1


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command not in ("build", "check"):
        sys.exit(__doc__)
    sys.exit(build() if command == "build" else check())
