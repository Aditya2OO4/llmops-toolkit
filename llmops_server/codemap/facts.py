"""The facts collected from one file (module.py) and read by resolve.py and roles.py."""

from __future__ import annotations

from dataclasses import dataclass, field

CALL_RESULT = "()"  # in a chain: the result of calling what comes before it
MAX_CALLS_PER_FUNCTION = 2000
Literal = str | list[str] | None  # a keyword value: a string or list of strings; None = not literal


@dataclass(frozen=True)
class Call:
    line: int
    chain: tuple[str, ...]  # the callee as written; CALL_RESULT marks the result of a call
    form: str  # name | attr | dynamic (subscript, call result, lambda) | method (of an expression)
    first_str: str | None = None  # the first positional argument, when it is a string literal


@dataclass(frozen=True)
class Origin:
    """How a variable got its value: by calling `ctor` (as written), or from a type annotation."""

    ctor: tuple[str, ...]
    first_str: str | None = None
    kw: tuple[tuple[str, Literal], ...] = ()

    def keyword(self, name: str, default: Literal = "") -> Literal:
        return dict(self.kw).get(name, default)


@dataclass(frozen=True)
class Decorator:
    chain: tuple[str, ...]
    called: bool
    first_str: str | None
    kw: tuple[tuple[str, Literal], ...]


@dataclass
class Func:
    qualname: str  # like Python's __qualname__: `Class.method`, `outer.<locals>.inner`
    line: int
    doc: str | None  # first docstring line, raw (build.py masks and cuts it)
    decorators: list[Decorator]
    cls: str | None  # the class this is a method of
    parent: str | None  # the function this is nested in
    calls: list[Call] = field(default_factory=list)
    locals: dict[str, Origin] = field(default_factory=dict)
    defs: dict[str, str] = field(default_factory=dict)  # nested def name -> qualname


@dataclass(frozen=True)
class Include:
    """`<target>.include_router(<child>, prefix=...)`; prefix None = not a literal."""

    scope: str | None  # the function it happens in; None = module level
    target: tuple[str, ...]
    child: tuple[str, ...]
    prefix: str | None


@dataclass
class Module:
    name: str  # dotted, from the path relative to the scanned folder
    file: str
    is_package: bool
    imports: dict[str, str] = field(default_factory=dict)  # local name -> dotted target
    consts: dict[str, str] = field(default_factory=dict)  # module-level NAME = "text"
    names: set[str] = field(default_factory=set)  # every module-level assigned name
    vars: dict[str, Origin] = field(default_factory=dict)  # module-level variables
    attrs: dict[tuple[str, str], Origin] = field(default_factory=dict)  # (class, attr) of self.x
    funcs: dict[str, Func] = field(default_factory=dict)
    classes: set[str] = field(default_factory=set)
    bases: dict[str, list[tuple[str, ...]]] = field(default_factory=dict)  # () = not a plain name
    includes: list[Include] = field(default_factory=list)
    wrapped: list[tuple[str | None, tuple[str, ...]]] = field(
        default_factory=list
    )  # track_llm(..)(f)
