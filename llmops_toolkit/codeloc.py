"""Where a step lives in the developer's code (docs/APP_MAP.md sections 2.2 and 2.3).

Produces the reserved span attrs `code.function`, `code.file` (relative to the project root, forward
slashes, never absolute) and `code.line`. Nothing here reads source code, arguments or values.
A file outside the project root, or in installed packages or the standard library, gets no keys.
`LLMOPS_CODE_LOCATION=off` turns every key off. Everything is guarded: it returns {} on any problem
and never raises into the host app.
"""

from __future__ import annotations

import functools
import inspect
import os
import sys
import sysconfig
from pathlib import PurePosixPath, PureWindowsPath
from typing import Any

RESERVED = ("code.function", "code.file", "code.line", "step.label")
LIBRARY_DIRS = frozenset({"site-packages", "dist-packages"})
MAX_PATH, MAX_FUNCTION, MAX_LABEL = 200, 200, 80
MAX_CACHE = 2048

_state: dict[str, str | None] = {"mode": "relative", "root": None}
_cache: dict[tuple[str, str], str | None] = {}
_frame = sys._getframe  # indirection so tests can make the lookup fail


def configure(mode: str = "relative", root: str | None = None) -> None:
    """Set the mode (`relative` or `off`) and the project root (default: the working directory)."""
    _state["mode"] = "off" if mode == "off" else "relative"
    try:
        _state["root"] = root if root is not None else os.getcwd()
    except OSError:  # the working directory was deleted
        _state["root"] = None
    _cache.clear()


def _token() -> tuple[str | None, str | None]:
    return _state["mode"], _state["root"]


def _root() -> str | None:
    if _state["root"] is None:
        try:
            _state["root"] = os.getcwd()
        except OSError:
            return None
    return _state["root"]


def _flavour(path: str) -> type[PurePosixPath] | type[PureWindowsPath]:
    windows = (len(path) > 1 and path[1] == ":") or path.startswith("\\\\")
    return PureWindowsPath if windows else PurePosixPath


def _stdlib_dirs() -> tuple[str, ...]:
    names = ("stdlib", "platstdlib", "purelib", "platlib")
    return tuple(os.path.realpath(p) for n in names if (p := sysconfig.get_paths().get(n)))


def _relative(filename: str, root: str) -> str | None:
    flavour = _flavour(root)
    host = (os.name == "nt") == (flavour is PureWindowsPath)
    if host:  # the real file system: resolve links so /var and /private/var compare equal
        root, filename = os.path.realpath(root), os.path.realpath(filename)
        if any(filename.startswith(d + os.sep) for d in _stdlib_dirs()):
            return None
    base, file = flavour(root), flavour(filename)
    if not file.is_absolute():
        file = base / file
    try:
        parts = file.relative_to(base).parts
    except ValueError:  # outside the project root
        return None
    if not parts or ".." in parts or LIBRARY_DIRS.intersection(parts):
        return None
    rel = "/".join(parts)
    return rel if len(rel) <= MAX_PATH else None


def relative_file(filename: str, root: str) -> str | None:
    """`filename` relative to `root` with forward slashes, or None when it is not project code."""
    if not filename or filename.startswith("<"):  # "<string>", "<frozen importlib...>"
        return None
    key = (root, filename)
    if key not in _cache:
        if len(_cache) >= MAX_CACHE:
            _cache.clear()
        try:
            _cache[key] = _relative(filename, root)
        except Exception:  # noqa: BLE001 - never raise into the host app
            _cache[key] = None
    return _cache[key]


def _build(filename: str, module: str | None, qualname: str, line: int) -> dict[str, Any]:
    root = _root()
    rel = relative_file(filename, root) if root else None
    if rel is None:
        return {}
    function = f"{module}.{qualname}" if module and qualname != module else qualname
    return {"code.function": function[:MAX_FUNCTION], "code.file": rel, "code.line": max(1, line)}


def function_attrs(fn: Any) -> dict[str, Any]:
    """The `code.*` attrs of a function (a route endpoint, a task's `run`, a decorated function)."""
    try:
        if _state["mode"] == "off" or fn is None:
            return {}
        target = fn
        while isinstance(target, functools.partial):
            target = target.func
        target = inspect.unwrap(target)  # follow functools.wraps to the real function
        target = getattr(target, "__func__", target)  # a bound method
        code = getattr(target, "__code__", None)
        if code is None:  # a callable object: the class that defines __call__ says where it lives
            for klass in type(target).__mro__:
                call = vars(klass).get("__call__")
                if call is not None:
                    target, code = call, getattr(call, "__code__", None)
                    break
        if code is None:
            return {}
        qualname = getattr(target, "__qualname__", None) or getattr(target, "__name__", "")
        return _build(
            code.co_filename, getattr(target, "__module__", None), qualname, code.co_firstlineno
        )
    except Exception:  # noqa: BLE001
        return {}


def caller_attrs(depth: int = 1) -> dict[str, Any]:
    """The `code.*` attrs of a calling frame: `depth` 0 = the function that called this one,
    1 = the function that called that one (use 1 from a helper like `span()`)."""
    try:
        if _state["mode"] == "off":
            return {}
        frame = _frame(depth + 1)
        code = frame.f_code
        module = frame.f_globals.get("__name__")
        qualname = getattr(code, "co_qualname", None) or code.co_name
        if qualname == "<module>":
            qualname = module or ""
        return _build(code.co_filename, module, qualname, frame.f_lineno)
    except Exception:  # noqa: BLE001 - e.g. no frame support: the span is emitted without them
        return {}


def merge(attrs: Any, loc: dict[str, Any] | None) -> dict[str, Any]:
    """User attrs plus the location, the four reserved keys first (the server keeps the first 32).

    A value the developer wrote under a reserved name wins over the SDK's guess."""
    try:
        user = dict(attrs or {})
    except Exception:  # noqa: BLE001 - not a mapping
        user = {}
    out: dict[str, Any] = {}
    for key in RESERVED:
        if key in user:
            out[key] = user.pop(key)
        elif loc and key in loc:
            out[key] = loc[key]
    label = out.get("step.label")
    if label is not None:
        out["step.label"] = str(label)[:MAX_LABEL]
    out.update(user)
    return out


class Lazy:
    """The location of a function, worked out on first use (the project root is only known after
    `init()`, but decorators run at import) and again only if the settings change."""

    def __init__(self, fn: Any) -> None:
        self.fn = fn
        self._attrs: dict[str, Any] = {}
        self._seen: tuple[str | None, str | None] | None = None

    def attrs(self) -> dict[str, Any]:
        token = _token()
        if self._seen != token:
            self._attrs, self._seen = function_attrs(self.fn), token
        return self._attrs
