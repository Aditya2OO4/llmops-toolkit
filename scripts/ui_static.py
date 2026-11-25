"""Keep the committed UI build (llmops_server/static) in step with the UI source (ui/).

    python scripts/ui_static.py build   # npm run build, copy ui/dist to static, write the stamp
    python scripts/ui_static.py check   # exit 1 when ui/ changed since the last build

A build is not byte-identical across machines (Node version, operating system), so the
check does not compare built files. It compares a hash of the UI *source* (line endings
normalised) with the one written at build time. Standard library only: CI runs it before
any Python packages are installed.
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
STAMP = STATIC / "BUILD_SOURCE_SHA256"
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
            files += [p for p in sorted(base.rglob("*")) if p.is_file() and not _is_test(p)]
    return files


def source_hash() -> str:
    digest = hashlib.sha256()
    for path in source_files():
        digest.update(path.relative_to(UI).as_posix().encode() + b"\0")
        digest.update(path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return digest.hexdigest()


def build() -> int:
    npm = shutil.which("npm")
    if npm is None:
        print("npm not found: install Node 20 or newer")
        return 1
    if subprocess.run([npm, "run", "build"], cwd=UI).returncode != 0:
        return 1
    shutil.rmtree(STATIC, ignore_errors=True)
    shutil.copytree(UI / "dist", STATIC)
    stamp = source_hash()
    STAMP.write_text(stamp + "\n", encoding="utf-8", newline="\n")
    print(f"llmops_server/static rebuilt from ui/ ({stamp[:12]})")
    return 0


def check() -> int:
    if not (STATIC / "index.html").is_file() or not STAMP.is_file():
        print("llmops_server/static has no build or stamp. Run: python scripts/ui_static.py build")
        return 1
    committed = STAMP.read_text(encoding="utf-8").strip()
    current = source_hash()
    if committed != current:
        print("::error::llmops_server/static is stale: ui/ changed since the last build")
        print(f"stamp {committed[:12]} but the source hashes to {current[:12]}")
        print("Run: python scripts/ui_static.py build   (then commit llmops_server/static)")
        return 1
    print(f"llmops_server/static matches ui/ ({current[:12]})")
    return 0


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command not in ("build", "check"):
        sys.exit(__doc__)
    sys.exit(build() if command == "build" else check())
