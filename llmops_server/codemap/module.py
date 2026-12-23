"""What one Python file contains, collected from its syntax tree (docs/APP_MAP.md Part 2).

Facts only, names as written (`client.chat.completions.create`): resolve.py turns them into project
functions, tasks, AI calls, databases and outside calls. The file is never imported or run.
"""

from __future__ import annotations

import ast

from llmops_server.codemap import detect
from llmops_server.codemap.facts import (
    CALL_RESULT,
    MAX_CALLS_PER_FUNCTION,
    Call,
    Decorator,
    Func,
    Include,
    Literal,
    Module,
    Origin,
)


def chain(node: ast.AST) -> tuple[str, ...]:
    """`a.b().c` -> ("a", "b", "()", "c"); () when the root is not a plain name."""
    parts: list[str] = []
    while True:
        if isinstance(node, ast.Attribute):
            parts.append(node.attr)
            node = node.value
        elif isinstance(node, ast.Call):
            parts.append(CALL_RESULT)
            node = node.func
        elif isinstance(node, ast.Name):
            parts.append(node.id)
            return tuple(reversed(parts))
        else:
            return ()


def _literal(node: ast.AST, consts: dict[str, str]) -> Literal:
    """A string, a list of strings, or the name of a module-level string constant."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name) and node.id in consts:
        return consts[node.id]
    if isinstance(node, (ast.List, ast.Tuple)) and all(
        isinstance(e, ast.Constant) and isinstance(e.value, str) for e in node.elts
    ):
        return [e.value for e in node.elts if isinstance(e, ast.Constant)]
    return None


def _first_str(call: ast.Call, consts: dict[str, str]) -> str | None:
    found = _literal(call.args[0], consts) if call.args else None
    return found if isinstance(found, str) else None


def _keywords(call: ast.Call, consts: dict[str, str]) -> tuple[tuple[str, Literal], ...]:
    return tuple((k.arg, _literal(k.value, consts)) for k in call.keywords if k.arg)


def _doc(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str | None:
    doc = ast.get_docstring(node)
    return next((line.strip() for line in doc.splitlines() if line.strip()), None) if doc else None


def _annotation(node: ast.AST | None) -> Origin | None:
    """`client: OpenAI`, `Optional[OpenAI]`, `OpenAI | None`, `Annotated[Session, ...]`."""
    if node is None:
        return None
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return _annotation(node.left) or _annotation(node.right)
    if isinstance(node, ast.Subscript):
        inner = node.slice
        return _annotation(inner.elts[0] if isinstance(inner, ast.Tuple) and inner.elts else inner)
    found = chain(node)
    return Origin(found) if found and CALL_RESULT not in found else None


def _root(ctor: tuple[str, ...]) -> str:
    """`("ChatOpenAI", "()", "bind_tools")` -> "ChatOpenAI": the name before the first call."""
    return ".".join(ctor[: ctor.index(CALL_RESULT)] if CALL_RESULT in ctor else ctor)


def _origin(value: ast.AST | None, consts: dict[str, str]) -> Origin | None:
    if isinstance(value, ast.Await):
        value = value.value
    if isinstance(value, ast.BinOp) and isinstance(value.op, ast.BitOr):  # LangChain `a | b`
        sides = [o for o in (_origin(value.right, consts), _origin(value.left, consts)) if o]
        model = (o for o in sides if detect.langchain_model(_root(o.ctor)))  # not the parser
        return next(model, sides[0] if sides else None)
    if isinstance(value, ast.Call):
        found = chain(value.func)
        if found:
            return Origin(found, _first_str(value, consts), _keywords(value, consts))
    return None


class _Collector:
    def __init__(self, module: Module) -> None:
        self.m = module

    def body(self, stmts: list[ast.stmt], prefix: str, func: Func | None, cls: str | None) -> None:
        for s in stmts:
            self.stmt(s, prefix, func, cls)

    def stmt(self, node: ast.stmt, prefix: str, func: Func | None, cls: str | None) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            self.function(node, prefix, func, cls)
            return
        if isinstance(node, ast.ClassDef):
            qual = prefix + node.name
            self.m.classes.add(qual)
            self.m.bases[qual] = [chain(b) for b in node.bases]
            self.body(node.body, qual + ".", func, qual)
            return
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            self.imports(node)
            return
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            self.assign(node, func)
        if isinstance(node, (ast.With, ast.AsyncWith)):
            for item in node.items:
                origin = _origin(item.context_expr, self.m.consts)
                if origin and isinstance(item.optional_vars, ast.Name):
                    self.bind(item.optional_vars.id, origin, func)
        for child in ast.iter_child_nodes(node):
            self.child(child, prefix, func, cls)

    def child(self, node: ast.AST, prefix: str, func: Func | None, cls: str | None) -> None:
        if isinstance(node, ast.stmt):
            self.stmt(node, prefix, func, cls)
        elif isinstance(node, ast.expr):
            self.expr(node, func)
        else:  # except handlers, match cases, with items, comprehensions, arguments
            for grand in ast.iter_child_nodes(node):
                self.child(grand, prefix, func, cls)

    def function(self, node, prefix: str, parent: Func | None, cls: str | None) -> None:
        qual = prefix + node.name
        decorators = [
            Decorator(
                chain(d.func if isinstance(d, ast.Call) else d),
                isinstance(d, ast.Call),
                _first_str(d, self.m.consts) if isinstance(d, ast.Call) else None,
                _keywords(d, self.m.consts) if isinstance(d, ast.Call) else (),
            )
            for d in node.decorator_list
        ]
        f = Func(
            qual, node.lineno, _doc(node), decorators, cls, parent.qualname if parent else None
        )
        args = node.args
        for a in [*args.posonlyargs, *args.args, *args.kwonlyargs]:
            origin = _annotation(a.annotation)
            if origin:
                f.locals[a.arg] = origin
        if parent is not None:
            parent.defs[node.name] = qual
        self.m.funcs[qual] = f
        self.body(node.body, qual + ".<locals>.", f, None)

    def imports(self, node: ast.Import | ast.ImportFrom) -> None:
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.asname:
                    self.m.imports[a.asname] = a.name
                else:
                    root = a.name.split(".")[0]
                    self.m.imports[root] = root
            return
        base = node.module or ""
        if node.level:
            package = self.m.name.split(".") if self.m.is_package else self.m.name.split(".")[:-1]
            if node.level - 1 > len(package):
                return  # goes above the scanned folder: cannot be followed
            package = package[: len(package) - (node.level - 1)]
            base = ".".join([*package, *([node.module] if node.module else [])])
        for a in node.names:
            if a.name != "*":
                self.m.imports[a.asname or a.name] = f"{base}.{a.name}" if base else a.name

    def assign(self, node: ast.Assign | ast.AnnAssign, func: Func | None) -> None:
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        text = node.value
        for t in targets if func is None else []:
            if isinstance(t, ast.Name):
                self.m.names.add(t.id)
                if isinstance(text, ast.Constant) and isinstance(text.value, str):
                    self.m.consts[t.id] = text.value
        origin = _origin(node.value, self.m.consts)
        if origin is None and isinstance(node, ast.AnnAssign):
            origin = _annotation(node.annotation)
        if origin is None:
            return
        for t in targets:
            if isinstance(t, ast.Name):
                self.bind(t.id, origin, func)
            elif (
                isinstance(t, ast.Attribute)
                and isinstance(t.value, ast.Name)
                and t.value.id == "self"
                and func is not None
            ):
                owner = self.class_of(func)
                if owner:
                    self.m.attrs[(owner, t.attr)] = origin

    def class_of(self, func: Func | None) -> str | None:
        while func is not None:
            if func.cls:
                return func.cls
            func = self.m.funcs.get(func.parent) if func.parent else None
        return None

    def bind(self, name: str, origin: Origin, func: Func | None) -> None:
        (func.locals if func is not None else self.m.vars)[name] = origin

    def expr(self, node: ast.expr, func: Func | None) -> None:
        for n in ast.walk(node):
            if not isinstance(n, ast.Call):
                continue
            f = n.func
            if isinstance(f, ast.Attribute) and f.attr == "include_router":
                self.include(n, func)
            if isinstance(f, ast.Call) and chain(f.func)[-1:] == ("track_llm",):
                wrapped = chain(n.args[0]) if n.args else ()
                if wrapped:
                    self.m.wrapped.append((func.qualname if func else None, wrapped))
                continue  # lo.track_llm(...)(fn) is a known wrapper, not a dynamic call
            if func is None or len(func.calls) >= MAX_CALLS_PER_FUNCTION:
                continue  # module-level code belongs to no function
            if isinstance(f, ast.Name):
                func.calls.append(Call(n.lineno, (f.id,), "name", _first_str(n, self.m.consts)))
            elif isinstance(f, ast.Attribute):
                found = chain(f)
                form = "attr" if found else "method"
                func.calls.append(Call(n.lineno, found, form, _first_str(n, self.m.consts)))
            else:
                func.calls.append(Call(n.lineno, (), "dynamic"))

    def include(self, n: ast.Call, func: Func | None) -> None:
        assert isinstance(n.func, ast.Attribute)
        child = (
            n.args[0] if n.args else next((k.value for k in n.keywords if k.arg == "router"), None)
        )
        prefix: str | None = ""
        for k in n.keywords:
            if k.arg == "prefix":
                value = _literal(k.value, self.m.consts)
                prefix = value if isinstance(value, str) else None
        self.m.includes.append(
            Include(
                func.qualname if func else None,
                chain(n.func.value),
                chain(child) if child is not None else (),
                prefix,
            )
        )


def module_name(rel: str) -> tuple[str, bool]:
    """`app/api/items.py` -> ("app.api.items", False); `app/__init__.py` -> ("app", True)."""
    parts = rel[: -len(".py")].split("/")
    if parts[-1] == "__init__":
        return ".".join(parts[:-1]) or "__init__", True
    return ".".join(parts), False


def collect(tree: ast.Module, rel: str) -> Module:
    name, is_package = module_name(rel)
    module = Module(name, rel, is_package)
    _Collector(module).body(tree.body, "", None, None)
    return module
