"""Which functions are routes, Celery tasks or wrapped by lo.track_llm (docs/APP_MAP.md Part 2).

Route paths join every prefix that can be followed: `APIRouter(prefix=...)`, then each
`include_router(..., prefix=...)` up to the FastAPI app. A prefix that is not a plain string, or a
router never added to an app the scan can see, makes the path incomplete (`path_complete: false`).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from llmops_server.codemap import detect
from llmops_server.codemap.resolve import Project

Key = tuple[str, str, str]  # (module, function or "", variable name)
MAX_MOUNTS = 5  # the same router added in more places than this: the first ones are shown


@dataclass
class Role:
    routes: list[tuple[str, str, bool]] = field(default_factory=list)  # (method, path, complete)
    task: str | None = None  # the name Celery gives the task
    tracked: bool = False


@dataclass
class Routing:
    routers: dict[Key, tuple[bool, str | None]] = field(default_factory=dict)  # app?, own prefix
    parents: dict[Key, list[tuple[Key | None, str | None]]] = field(default_factory=dict)

    def prefixes(self, key: Key, seen: frozenset[Key] = frozenset()) -> list[tuple[str, bool]]:
        """Every full prefix of a router (with its own), and whether all of it could be followed."""
        is_app, own = self.routers[key]
        if is_app:
            return [("", True)]
        own_text, own_ok = (own, True) if own is not None else ("", False)
        out: list[tuple[str, bool]] = []
        for parent, added in self.parents.get(key, []) or [(None, "")]:
            if parent is None or parent in seen or parent not in self.routers:
                out.append((own_text, False))
                continue
            added_text = added if added is not None else ""
            for above, ok in self.prefixes(parent, seen | {key}):
                out.append((above + added_text + own_text, ok and own_ok and added is not None))
        return list(dict.fromkeys(out))[:MAX_MOUNTS]


def routing(project: Project, warnings: list[tuple[str, str]]) -> Routing:
    r = Routing()
    for m in project.modules.values():
        scopes = [(None, m.vars), *((f, f.locals) for f in m.funcs.values())]
        for scope, variables in scopes:
            for name, origin in variables.items():
                made = project.qualify(m, scope, origin.ctor)
                if made in detect.ROUTER_CLASSES:
                    prefix = origin.keyword("prefix")
                    key = (m.name, scope.qualname if scope else "", name)
                    r.routers[key] = (
                        made in detect.APP_CLASSES,
                        prefix if isinstance(prefix, str) else None,
                    )
    for m in project.modules.values():
        for inc in m.includes:
            scope = m.funcs.get(inc.scope) if inc.scope else None
            child = project.var(m, scope, inc.child)
            if child is None or child.key not in r.routers:
                warnings.append(
                    (m.file, "a router added with include_router could not be followed")
                )
                continue
            parent = project.var(m, scope, inc.target)
            parent_key = parent.key if parent and parent.key in r.routers else None
            r.parents.setdefault(child.key, []).append((parent_key, inc.prefix))
    return r


def roles(project: Project, r: Routing, warnings: list[tuple[str, str]]) -> dict[str, Role]:
    out: dict[str, Role] = {}
    for fid, (m, f) in project.funcs.items():
        role = out.setdefault(fid, Role())
        scope = project.enclosing(m, f)
        for d in f.decorators:
            if not d.chain:
                continue
            last, kw = d.chain[-1], dict(d.kw)
            if last == detect.TRACK_LLM:
                role.tracked = True
                continue
            if project.qualify(m, scope, d.chain) in detect.SHARED_TASK:
                role.task = _task_name(kw, m.name, f.qualname)
                continue
            owner = project.var(m, scope, d.chain[:-1]) if len(d.chain) >= 2 else None
            if owner is None:
                continue
            if last == "task" and project.made_by(owner) in detect.CELERY_CLASSES:
                role.task = _task_name(kw, m.name, f.qualname)
            elif (
                d.called
                and owner.key in r.routers
                and last in detect.ROUTE_VERBS | detect.ROUTE_ANY
            ):
                path = d.first_str if d.first_str is not None else kw.get("path")
                if not isinstance(path, str):
                    warnings.append((m.file, f"the path of {f.qualname} is not a plain string"))
                methods = [last.upper()] if last in detect.ROUTE_VERBS else kw.get("methods")
                if not isinstance(methods, list) or not methods:
                    methods = ["GET"]
                for prefix, ok in r.prefixes(owner.key):
                    for method in methods:
                        full = prefix + (path if isinstance(path, str) else "/?")
                        role.routes.append((method.upper(), full, ok and isinstance(path, str)))
    for m in project.modules.values():
        for scope_name, wrapped in m.wrapped:  # lo.track_llm(...)(fn)
            scope = m.funcs.get(scope_name) if scope_name else None
            found = project.lookup(m, scope, wrapped[0])
            fid = None
            if found and found[0] == "def" and len(wrapped) == 1:
                fid = str(found[1])
            elif found and found[0] == "module" and len(wrapped) == 2:
                fid = f"{found[1]}.{wrapped[1]}"
            if fid in out:
                out[fid].tracked = True
    return out


def _task_name(kw: dict, module: str, qualname: str) -> str:
    name = kw.get("name")
    return name if isinstance(name, str) and name else f"{module}.{qualname.split('.')[-1]}"
