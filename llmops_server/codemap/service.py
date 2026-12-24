"""Where the server may read code, and a short cache (docs/APP_MAP.md Part 2, "Safety").

Only inside LLMOPS_CODE_MAP_ROOT. `dir` must be a plain relative folder: no `..`, no absolute or
drive paths, no backslashes; after links are resolved it must still be inside the root.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from pathlib import Path

from llmops_server.codemap.build import Options, scan
from llmops_server.codemap.schema import CodeGraph

CACHE_S = 30.0  # a page refresh does not read the code again
CACHE_MAX = 8
BAD_DIR = "`dir` must be a folder inside the code map folder, written like `app/api`."


class BadDir(ValueError):
    """The `dir` parameter is not allowed (a 400 for the caller)."""


class Unreadable(OSError):
    """LLMOPS_CODE_MAP_ROOT is missing or cannot be opened."""


def folder(root_setting: str, sub: str | None) -> Path:
    """The folder to read: the configured root, or `sub` inside it."""
    try:
        base = Path(root_setting).expanduser().resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise Unreadable() from exc
    if not base.is_dir():
        raise Unreadable()
    if not sub:
        return base
    parts = sub.split("/")
    if "\\" in sub or ":" in sub or sub.startswith("/") or any(p in ("", ".", "..") for p in parts):
        raise BadDir(BAD_DIR)
    target = base.joinpath(*parts).resolve()
    try:
        target.relative_to(base)  # a link inside the root that points outside it
    except ValueError as exc:
        raise BadDir(BAD_DIR) from exc
    if not target.is_dir():
        raise BadDir("There is no such folder inside the code map folder.")
    return target


class Cache:
    """One scan at a time; the answer is reused for CACHE_S seconds."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self.lock = threading.Lock()
        self.items: dict[tuple[str, Options], tuple[float, CodeGraph]] = {}

    def get(self, path: Path, options: Options) -> CodeGraph:
        key = (str(path), options)
        with self.lock:
            hit = self.items.get(key)
            if hit and self.clock() - hit[0] < CACHE_S:
                return hit[1]
            graph = scan(path, options)
            if len(self.items) >= CACHE_MAX:
                self.items.pop(min(self.items, key=lambda k: self.items[k][0]))
            self.items[key] = (self.clock(), graph)
            return graph
