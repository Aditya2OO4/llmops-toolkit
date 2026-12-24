"""Find and read the Python files of a project, read-only (docs/APP_MAP.md Part 2, "Safety").

Only files ending in `.py` are ever opened, in binary read mode; nothing is written, moved or
deleted. Links that point outside the folder are not followed. Every read or parse problem becomes
a warning on that file: one bad file never stops the scan.
"""

from __future__ import annotations

import ast
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

IGNORED_DIRS = frozenset(
    {".venv", "venv", "node_modules", ".git", "__pycache__", "build", "dist", "site-packages"}
)
TEST_DIRS = frozenset({"tests", "test"})
# ast.parse can fail in more ways than SyntaxError: null bytes (ValueError on 3.10/3.11), deep
# nesting (RecursionError), huge inputs (MemoryError), bad encodings (UnicodeError).
PARSE_ERRORS = (SyntaxError, ValueError, RecursionError, MemoryError, UnicodeError, OverflowError)


@dataclass
class Found:
    """The files to read, and what was left out on the way."""

    files: list[tuple[Path, str]] = field(default_factory=list)  # (absolute path, relative posix)
    skipped: int = 0
    warnings: list[tuple[str, str]] = field(default_factory=list)  # (relative file, message)
    truncated: bool = False


def _is_test_file(name: str) -> bool:
    return name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py"


def _inside(path: Path, root: Path) -> bool:
    try:
        Path(os.path.realpath(path)).relative_to(root)
    except ValueError:
        return False
    return True


def find(root: Path, include_tests: bool, max_files: int) -> Found:
    """The `.py` files under `root` (already resolved), sorted, at most `max_files`."""
    found = Found()
    for here, dirs, names in os.walk(root, followlinks=False):
        base = Path(here)
        keep = []
        for d in sorted(dirs):
            if d.startswith(".") or d in IGNORED_DIRS or (not include_tests and d in TEST_DIRS):
                continue
            if (base / d).is_symlink():  # never followed (os.walk would not either)
                rel = (base / d).relative_to(root).as_posix()
                found.warnings.append((rel, "a folder link was not followed"))
                continue
            keep.append(d)
        dirs[:] = keep
        for name in sorted(names):
            if not name.endswith(".py") or name.startswith("."):
                continue
            if not include_tests and _is_test_file(name):
                continue
            path = base / name
            rel = path.relative_to(root).as_posix()
            if path.is_symlink() and not _inside(path, root):
                found.warnings.append((rel, "a link to a file outside the folder was not followed"))
                found.skipped += 1
                continue
            if len(found.files) >= max_files:
                found.truncated = True
                found.skipped += 1
                continue
            found.files.append((path, rel))
    if found.truncated:
        found.warnings.append(("", f"more than {max_files} Python files: only the first were read"))
    return found


def read(path: Path, root: Path, max_bytes: int) -> bytes | str:
    """The file's bytes, or a plain-words reason it was not read."""
    if not path.name.endswith(".py"):  # the one rule that keeps .env and config files out
        return "not a Python file"
    if not _inside(path, root):
        return "a link to a file outside the folder was not followed"
    try:
        if path.stat().st_size > max_bytes:
            return f"larger than {max_bytes // 1024} KB, not read"
        with open(path, "rb") as fh:  # binary read only
            data = fh.read(max_bytes + 1)
    except OSError as exc:  # the message would carry an absolute path: name the error only
        return f"could not be read ({type(exc).__name__})"
    if len(data) > max_bytes:
        return f"larger than {max_bytes // 1024} KB, not read"
    return data


def parse(data: bytes, rel: str, parser: Callable[..., ast.Module] = ast.parse) -> ast.Module | str:
    """The syntax tree, or a plain-words reason. Parsing never runs the code."""
    try:
        return parser(data, filename=rel)
    except SyntaxError as exc:
        where = f" on line {exc.lineno}" if exc.lineno else ""
        return f"could not be read: syntax error{where}"
    except PARSE_ERRORS as exc:
        return f"could not be read ({type(exc).__name__})"
