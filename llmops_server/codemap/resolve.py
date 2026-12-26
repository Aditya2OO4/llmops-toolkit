"""Follow names through imports and variables (docs/APP_MAP.md Part 2, "How calls are followed").

Only what can be followed for certain becomes an arrow. A call that might go into the project but
cannot be followed (a subscript, the result of a call, a parameter without a type, a missing
attribute of a project module, `.delay` on something unknown) is counted as unresolved, never
guessed. Method calls on objects of unknown type (`items.append`) are not counted.
"""

from __future__ import annotations

import builtins
from dataclasses import dataclass

from llmops_server.codemap import detect
from llmops_server.codemap.facts import CALL_RESULT, Call, Func, Module, Origin

BUILTINS = frozenset(dir(builtins))
MAX_DEPTH = 4  # variable made from a variable made from ...: give up after this


@dataclass(frozen=True, eq=False)
class Var:
    origin: Origin
    module: Module
    scope: Func | None  # the function it is local to; None = module level
    name: str

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.module.name, self.scope.qualname if self.scope else "", self.name)


@dataclass(frozen=True)
class Target:
    kind: str  # function | enqueue | enqueue_name | llm | datastore | http | unresolved
    value: str = ""


UNRESOLVED = Target("unresolved")
Found = tuple[str, object]  # (kind, value): def class module var value dotted missing builtin


class Project:
    def __init__(self, modules: list[Module]) -> None:
        self.modules = {m.name: m for m in modules}
        self.funcs = {f"{m.name}.{q}": (m, f) for m in modules for q, f in m.funcs.items()}
        self.classes = {f"{m.name}.{c}": (m, c) for m in modules for c in m.classes}

    # -- names -------------------------------------------------------------------------------

    def from_dotted(self, dotted: str, depth: int = 0) -> Found:
        """An import target: a project function, class, variable or module, or an outside name.
        Names a package re-exports (`from .spans import span` in __init__) are followed."""
        if dotted in self.funcs:
            return ("def", dotted)
        if dotted in self.classes:
            return ("class", dotted)
        if dotted in self.modules:
            return ("module", dotted)
        mod, _, attr = dotted.rpartition(".")
        owner = self.modules.get(mod)
        if owner is None:
            return ("dotted", dotted)
        if attr in owner.vars:
            return ("var", Var(owner.vars[attr], owner, None, attr))
        if attr in owner.names:
            return ("value", dotted)  # a module-level value that was not made by a call
        again = owner.imports.get(attr)
        if again and again != dotted and depth < MAX_DEPTH:
            return self.from_dotted(again, depth + 1)
        return ("missing", dotted)  # a project module without that name

    def lookup(self, m: Module, func: Func | None, name: str) -> Found | None:
        f = func
        while f is not None:
            if name in f.defs:
                return ("def", f"{m.name}.{f.defs[name]}")
            if name in f.locals:
                return ("var", Var(f.locals[name], m, f, name))
            f = m.funcs.get(f.parent) if f.parent else None
        if name in m.vars:
            return ("var", Var(m.vars[name], m, None, name))
        if name in m.funcs:
            return ("def", f"{m.name}.{name}")
        if name in m.classes:
            return ("class", f"{m.name}.{name}")
        if name in m.imports:
            return self.from_dotted(m.imports[name])
        if name in BUILTINS:
            return ("builtin", name)
        return None

    def walk(self, m: Module, func: Func | None, chain: tuple[str, ...]):
        """Follow the head of a chain through project modules: `pkg.mod.f.delay` -> (def, delay)."""
        found = self.lookup(m, func, chain[0])
        rest = chain[1:]
        while found and found[0] == "module" and rest and rest[0] != CALL_RESULT:
            found = self.from_dotted(f"{found[1]}.{rest[0]}")
            rest = rest[1:]
        return found, rest

    def qualify(self, m: Module, func: Func | None, chain: tuple[str, ...], depth: int = 0):
        """The dotted name of a chain; a variable becomes `<what made it>.()`. None if unknown."""
        if not chain or depth > MAX_DEPTH:
            return None
        found, rest = self.walk(m, func, chain)
        if found is None:
            return None
        kind, value = found
        if kind in ("dotted", "module", "def", "class", "value"):
            return ".".join([str(value), *rest])
        if isinstance(value, Var):
            base = self.qualify(value.module, value.scope, value.origin.ctor, depth + 1)
            return ".".join([base, CALL_RESULT, *rest]) if base else None
        return None

    def var(self, m: Module, func: Func | None, chain: tuple[str, ...]) -> Var | None:
        """The project variable a chain names: `router` or `items.router`."""
        if not chain:
            return None
        found, rest = self.walk(m, func, chain)
        value = found[1] if found and not rest else None
        return value if isinstance(value, Var) else None

    def made_by(self, v: Var) -> str | None:
        """The dotted name of the class or function that made a variable."""
        return self.qualify(v.module, v.scope, v.origin.ctor)

    @staticmethod
    def class_of(m: Module, func: Func | None) -> str | None:
        while func is not None:
            if func.cls:
                return func.cls
            func = m.funcs.get(func.parent) if func.parent else None
        return None

    def enclosing(self, m: Module, func: Func) -> Func | None:
        """Decorators run in the scope around the function."""
        return m.funcs.get(func.parent) if func.parent else None

    # -- calls -------------------------------------------------------------------------------

    def call(self, m: Module, func: Func, c: Call) -> Target | None:
        """What one call in `func` reaches, or None when it is nothing the map shows."""
        if c.form == "dynamic":
            return UNRESOLVED
        if c.form == "method":
            return None
        ch = c.chain
        if ch[0] in ("self", "cls") and len(ch) >= 2:
            return self._self_call(m, func, c)
        found, rest = self.walk(m, func, ch)
        if found is None:  # a parameter without a type, a star import...
            return UNRESOLVED if c.form == "name" or ch[-1] in detect.ENQUEUE_METHODS else None
        kind, value = found
        if kind == "builtin":
            return None
        if kind in ("missing", "module"):
            return UNRESOLVED  # a project module without that name, or calling a module
        if kind == "value":
            return None if rest else UNRESOLVED  # a method of a constant, or calling a value
        if kind == "def":
            if not rest:
                return Target("function", str(value))
            if len(rest) == 1 and rest[0] in detect.ENQUEUE_METHODS:
                return Target("enqueue", str(value))
            return None
        if kind == "class":
            method = ".".join([str(value), *rest])
            return Target("function", method) if rest and method in self.funcs else None
        if isinstance(value, Var):
            if not rest:
                return UNRESOLVED  # calling an object: what it runs cannot be known
            base = self.made_by(value)
            if base is None:
                return UNRESOLVED if ch[-1] in detect.ENQUEUE_METHODS else None
            if rest[-1] == "send_task" and base in detect.CELERY_CLASSES:
                return Target("enqueue_name", c.first_str) if c.first_str else UNRESOLVED
            return library_use(".".join([base, CALL_RESULT, *rest]), value.origin.first_str)
        return library_use(".".join([str(value), *rest]), c.first_str)  # an outside library

    def _self_call(self, m: Module, func: Func, c: Call) -> Target | None:
        owner = self.class_of(m, func)
        if owner is None:
            return None
        if len(c.chain) == 2:
            return self.method(m, owner, c.chain[1])
        origin = m.attrs.get((owner, c.chain[1]))
        if origin is None:
            return None
        base = self.qualify(m, None, origin.ctor)
        if base is None:
            return None
        return library_use(".".join([base, CALL_RESULT, *c.chain[2:]]), origin.first_str)

    def method(self, m: Module, cls: str, name: str, depth: int = 0) -> Target | None:
        """`self.name()`: the class, then its project base classes. None when a base class comes
        from a library (the method may live there); unresolved when it is found nowhere."""
        fid = f"{m.name}.{cls}.{name}"
        if fid in self.funcs:
            return Target("function", fid)
        outside = False
        for base in m.bases.get(cls, []):
            found, rest = self.walk(m, None, base) if base else (None, ())
            if not found or found[0] != "class" or rest or depth >= MAX_DEPTH:
                outside = True
                continue
            home, qual = self.classes[str(found[1])]
            hit = self.method(home, qual, name, depth + 1)
            if hit is not None and hit != UNRESOLVED:
                return hit
            outside = outside or hit is None
        return None if outside else UNRESOLVED


def library_use(dotted: str, first_str: str | None) -> Target | None:
    """`openai.OpenAI.().chat.completions.create` -> an AI call to openai, and so on."""
    parts = dotted.split(".")
    method = parts[-1]
    root = ".".join(parts[: parts.index(CALL_RESULT)]) if CALL_RESULT in parts else dotted
    provider = detect.llm_provider(root)
    if provider and method in detect.LLM_METHODS:
        return Target("llm", provider)
    kind = detect.datastore(root, first_str)
    if kind:
        return Target("datastore", kind)
    lib = detect.http_library(root)
    if lib and method in detect.HTTP_METHODS:
        return Target("http", lib)
    return None
