"""Load and validate an eval dataset (YAML). Errors name the file and the offending field.

```yaml
name: research_assistant
service: demo                      # optional; the app being evaluated (dashboard dropdown)
target: myapp.pipeline:answer      # callable(input) -> output (sync or async)
prompt_version: v1                 # optional default; `--prompt-version` overrides
evaluators:
  - keyword_match
  - {name: latency_budget, max_latency_s: 5}
cases:
  - id: q1
    input: {question: "What is RAG?"}
    expect: {contains: ["retrieval"], must_cite: true}
```
"""

from __future__ import annotations

import importlib
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_SERVICE_RE = re.compile(r"^[a-z0-9._-]{1,64}$")


class DatasetError(ValueError):
    pass


@dataclass
class Case:
    id: str
    input: Any
    expect: dict[str, Any] = field(default_factory=dict)


@dataclass
class EvaluatorSpec:
    name: str
    params: dict[str, Any] = field(default_factory=dict)


@dataclass
class Dataset:
    name: str
    target: str
    cases: list[Case]
    evaluators: list[EvaluatorSpec]
    service: str | None = None
    prompt_version: str | None = None
    path: Path | None = None


def _evaluators(raw: Any, where: str) -> list[EvaluatorSpec]:
    from llmops_toolkit.eval.evaluators import registry

    if not isinstance(raw, list) or not raw:
        raise DatasetError(f"{where}: 'evaluators' must be a non-empty list")
    specs = []
    for item in raw:
        if isinstance(item, str):
            spec = EvaluatorSpec(item)
        elif isinstance(item, dict) and isinstance(item.get("name"), str):
            spec = EvaluatorSpec(item["name"], {k: v for k, v in item.items() if k != "name"})
        else:
            raise DatasetError(f"{where}: evaluator entries are a name or {{name: ..., params}}")
        if spec.name not in registry.names():
            known = ", ".join(sorted(registry.names()))
            raise DatasetError(f"{where}: unknown evaluator '{spec.name}' (known: {known})")
        specs.append(spec)
    return specs


def _cases(raw: Any, where: str) -> list[Case]:
    if not isinstance(raw, list) or not raw:
        raise DatasetError(f"{where}: 'cases' must be a non-empty list")
    cases, seen = [], set()
    for i, item in enumerate(raw):
        if not isinstance(item, dict) or "input" not in item:
            raise DatasetError(f"{where}: case #{i + 1} needs 'id' and 'input'")
        case_id = str(item.get("id", ""))
        if not case_id or len(case_id) > 128:
            raise DatasetError(f"{where}: case #{i + 1}: 'id' must be 1-128 characters")
        if case_id in seen:
            raise DatasetError(f"{where}: duplicate case id '{case_id}'")
        seen.add(case_id)
        expect = item.get("expect") or {}
        if not isinstance(expect, dict):
            raise DatasetError(f"{where}: case '{case_id}': 'expect' must be a mapping")
        cases.append(Case(case_id, item["input"], expect))
    return cases


def parse(data: Any, where: str = "dataset") -> Dataset:
    if not isinstance(data, dict):
        raise DatasetError(f"{where}: top level must be a mapping")
    name = data.get("name")
    if not isinstance(name, str) or not _NAME_RE.match(name):
        raise DatasetError(f"{where}: 'name' must match [A-Za-z0-9._-]{{1,64}}")
    target = data.get("target")
    if not isinstance(target, str) or ":" not in target:
        raise DatasetError(f"{where}: 'target' must look like 'package.module:function'")
    service = data.get("service")
    if service is not None and (not isinstance(service, str) or not _SERVICE_RE.match(service)):
        raise DatasetError(f"{where}: 'service' must match [a-z0-9._-]{{1,64}}")
    version = data.get("prompt_version")
    return Dataset(
        name=name,
        target=target,
        cases=_cases(data.get("cases"), where),
        evaluators=_evaluators(data.get("evaluators"), where),
        service=service,
        prompt_version=str(version) if version is not None else None,
    )


def load(path: str | Path) -> Dataset:
    import yaml  # `pip install "llmops-toolkit[eval]"`

    p = Path(path)
    try:
        data = yaml.safe_load(p.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise DatasetError(f"{p}: file not found") from exc
    except yaml.YAMLError as exc:
        raise DatasetError(f"{p}: invalid YAML ({exc})") from exc
    ds = parse(data, str(p))
    ds.path = p
    return ds


def resolve_target(spec: str) -> Callable[..., Any]:
    """Import 'package.module:function' (the current directory is importable)."""
    module_name, _, attr = spec.partition(":")
    if str(Path.cwd()) not in sys.path:
        sys.path.insert(0, str(Path.cwd()))
    try:
        obj: Any = importlib.import_module(module_name)
        for part in attr.split("."):
            obj = getattr(obj, part)
    except (ImportError, AttributeError) as exc:
        raise DatasetError(f"cannot import target '{spec}': {exc}") from exc
    if not callable(obj):
        raise DatasetError(f"target '{spec}' is not callable")
    return obj
