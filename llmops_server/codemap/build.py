"""Scan a folder and build the code map (docs/APP_MAP.md Part 2). Read-only, `ast` only.

Shown: every route and Celery task, every project function reachable from them, every function
that calls an AI model (and what it reaches), and the AI calls, databases and outside HTTP calls
those functions use. Functions nothing reaches are left out.
"""

from __future__ import annotations

import ast
import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from llmops_server.codemap import detect, files
from llmops_server.codemap.facts import Module
from llmops_server.codemap.module import collect
from llmops_server.codemap.resolve import Project, Target
from llmops_server.codemap.roles import Role, roles, routing
from llmops_server.codemap.schema import (
    MAX_SUMMARY,
    NODE_TYPES,
    CodeEdge,
    CodeGraph,
    CodeNode,
    CodeStats,
    CodeWarning,
)


@dataclass(frozen=True)
class Options:
    include_tests: bool = False
    max_files: int = 5000
    max_file_bytes: int = 1024 * 1024
    time_budget_s: float = 10.0
    max_nodes: int = 2000


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def read_modules(root: Path, o: Options, clock: Callable[[], float], parser) -> tuple:
    deadline = clock() + o.time_budget_s
    found = files.find(root, o.include_tests, o.max_files)
    warnings, skipped, truncated = list(found.warnings), found.skipped, found.truncated
    modules: list[Module] = []
    for i, (path, rel) in enumerate(found.files):
        if clock() > deadline:
            left = len(found.files) - i
            warnings.append(
                ("", f"the {o.time_budget_s:g} s time limit was reached: {left} files not read")
            )
            skipped, truncated = skipped + left, True
            break
        data = files.read(path, root, o.max_file_bytes)
        tree = files.parse(data, rel, parser) if isinstance(data, bytes) else data
        if isinstance(tree, str):
            warnings.append((rel, tree))
            skipped += 1
            continue
        try:
            modules.append(collect(tree, rel))
        except (RecursionError, MemoryError) as exc:
            warnings.append((rel, f"could not be read ({type(exc).__name__})"))
            skipped += 1
    return modules, warnings, skipped, truncated


def scan(
    root: Path,
    options: Options | None = None,
    clock: Callable[[], float] = time.monotonic,
    parser: Callable[..., ast.Module] = ast.parse,
) -> CodeGraph:
    """The code map of `root` (an existing folder; callers check where it is)."""
    o = options or Options()
    root = root.resolve()
    modules, warnings, skipped, truncated = read_modules(root, o, clock, parser)
    project = Project(modules)
    r = routing(project, warnings)
    role = roles(project, r, warnings)
    g = _Graph(project, role)
    g.build()
    nodes = sorted(
        g.nodes.values(), key=lambda n: (NODE_TYPES.index(n.type), n.file or "", n.line or 0, n.id)
    )
    if len(nodes) > o.max_nodes:
        warnings.append(("", f"more than {o.max_nodes} parts: only the first are shown"))
        nodes, truncated = nodes[: o.max_nodes], True
    kept = {n.id for n in nodes}
    edges = sorted(
        (e for e in g.edges if e[0] in kept and e[1] in kept), key=lambda e: (e[0], e[1], e[2])
    )
    _summarise(nodes, edges, g)
    counts = {t: 0 for t in NODE_TYPES}
    for n in nodes:
        counts[n.type] += 1
    return CodeGraph(
        root=root.name or "project",
        nodes=nodes,
        edges=[CodeEdge(**{"from": a, "to": b, "type": t}) for a, b, t in edges],
        warnings=[CodeWarning(file=f, message=msg) for f, msg in warnings[:200]],
        stats=CodeStats(
            files_scanned=len(modules),
            files_skipped=skipped,
            unresolved_calls=g.unresolved,
            nodes_by_type=counts,
            edges=len(edges),
            truncated=truncated,
            include_tests=o.include_tests,
        ),
    )


class _Graph:
    def __init__(self, project: Project, role: dict[str, Role]) -> None:
        self.p, self.role = project, role
        self.targets: dict[str, list[tuple[Target, int]]] = defaultdict(list)
        self.nodes: dict[str, CodeNode] = {}
        self.edges: set[tuple[str, str, str]] = set()
        self.users: dict[str, set[str]] = defaultdict(set)  # library node -> functions using it
        self.unresolved = 0
        self.tasks = {r.task: fid for fid, r in role.items() if r.task}

    def ids(self, fid: str) -> list[str]:
        r = self.role[fid]
        if r.routes:
            return [f"route:{fid}:{m} {path}" for m, path, _ in r.routes]
        return [f"task:{fid}"] if r.task else [fid]

    def build(self) -> None:
        for fid, (m, f) in self.p.funcs.items():
            for c in f.calls:
                t = self.p.call(m, f, c)
                if t is not None and t.kind == "enqueue_name":
                    t = Target("enqueue", self.tasks[t.value]) if t.value in self.tasks else None
                    self.unresolved += t is None
                elif t is not None and t.kind == "enqueue" and not self.role[t.value].task:
                    t, self.unresolved = None, self.unresolved + 1  # .delay on a non-task
                elif t is not None and t.kind == "unresolved":
                    t, self.unresolved = None, self.unresolved + 1
                if t is not None:
                    self.targets[fid].append((t, c.line))
        starts = [
            fid
            for fid, r in self.role.items()
            if r.routes or r.task or any(t.kind == "llm" for t, _ in self.targets[fid])
        ]
        shown, queue = set(starts), list(starts)
        while queue:
            for t, _ in self.targets[queue.pop()]:
                if t.kind in ("function", "enqueue") and t.value not in shown:
                    shown.add(t.value)
                    queue.append(t.value)
        for fid in sorted(shown):
            self._code_nodes(fid)
        for fid in sorted(shown):
            self._links(fid)

    def _code_nodes(self, fid: str) -> None:
        m, f = self.p.funcs[fid]
        r = self.role[fid]
        doc = detect.safe_doc(f.doc)
        common = {"file": m.file, "line": f.line, "function": fid, "summary": doc or ""}
        common["summary_source"] = "docstring" if doc else "generated"
        for method, path, complete in r.routes:
            nid = f"route:{fid}:{method} {path}"
            self.nodes[nid] = CodeNode(
                id=nid, type="route", label=f"{method} {path}", method=method, path=path,
                path_complete=complete, **common,
            )  # fmt: skip
        if not r.routes and r.task:
            self.nodes[f"task:{fid}"] = CodeNode(
                id=f"task:{fid}", type="task", label=r.task, task_name=r.task, **common
            )
        if not r.routes and not r.task:
            self.nodes[fid] = CodeNode(id=fid, type="function", label=f.qualname, **common)

    def _links(self, fid: str) -> None:
        m, f = self.p.funcs[fid]
        for t, line in self.targets[fid]:
            if t.kind in ("function", "enqueue"):
                ends = self.ids(t.value)
                kind = "calls" if t.kind == "function" else "enqueues"
            else:
                ends = [self._library_node(fid, t, m.file, line)]
                kind = "uses"
            for a in self.ids(fid):
                for b in ends:
                    if a != b:
                        self.edges.add((a, b, kind))

    def _library_node(self, fid: str, t: Target, file: str, line: int) -> str:
        if t.kind == "llm":
            nid = f"llm_call:{fid}:{t.value}"
            node = self.nodes.get(nid)
            if node is None:
                short = self.p.funcs[fid][1].qualname.split(".")[-1]
                node = self.nodes[nid] = CodeNode(
                    id=nid, type="llm_call", label=f"{t.value} call in {short}", file=file,
                    line=line, summary="", summary_source="generated", function=fid,
                    provider=t.value, tracked=self.role[fid].tracked,
                )  # fmt: skip
            if line not in node.lines and len(node.lines) < 50:
                node.lines.append(line)
                node.line = min(node.lines)
            return nid
        kind = "datastore" if t.kind == "datastore" else "external_http"
        nid = f"{kind}:{t.value}"
        label = (
            detect.DATASTORE_LABELS.get(t.value, t.value)
            if kind == "datastore"
            else f"HTTP calls ({t.value})"
        )
        node = self.nodes.get(nid)
        if node is None or (file, line) < (node.file or "", node.line or 0):
            self.nodes[nid] = CodeNode(
                id=nid, type=kind, label=label, file=file, line=line, summary="",
                summary_source="generated", library=t.value,
            )  # fmt: skip
        self.users[nid].add(fid)
        return nid


def _summarise(nodes: list[CodeNode], edges: list[tuple[str, str, str]], g: _Graph) -> None:
    """The plain-English line for parts without a docstring, from the name and its arrows."""
    by_id = {n.id: n for n in nodes}
    out: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for a, b, kind in edges:
        out[a].append((b, kind))
    for n in nodes:
        if n.summary_source == "docstring":
            continue
        if n.type == "llm_call":
            n.summary = (
                f"Calls the {n.provider} API in {n.function} ({_plural(len(n.lines), 'place')})"[
                    :MAX_SUMMARY
                ]
            )
            continue
        if n.type in ("datastore", "external_http"):
            what = n.label if n.type == "datastore" else f"Outside HTTP calls with {n.library}"
            n.summary = f"{what}, used by {_plural(len(g.users[n.id]), 'function')}"[:MAX_SUMMARY]
            continue
        calls = sum(1 for _, k in out[n.id] if k == "calls")
        starts = sum(1 for _, k in out[n.id] if k == "enqueues")
        uses = sorted(
            {by_id[b].provider or by_id[b].library or "" for b, k in out[n.id] if k == "uses"}
        )
        parts = [f"calls {_plural(calls, 'function')}"] if calls else []
        if starts:
            parts.append(f"starts {_plural(starts, 'background task')}")
        if uses:
            parts.append("uses " + ", ".join(uses))
        head = {"route": "Route", "task": "Background task", "function": "Function"}[n.type]
        n.summary = (f"{head} {n.label}" + (f" - {', '.join(parts)}" if parts else ""))[
            :MAX_SUMMARY
        ]
