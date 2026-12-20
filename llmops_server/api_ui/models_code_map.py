"""Response model of the code map (docs/UI_API.md, amendment U-2; docs/APP_MAP.md Part 2).

The OpenAPI schema and ui/src/api/types.ts are generated from these models; the code map itself
(`map`) is the same `schema_version` 1 JSON that `llmops map scan` prints.
"""

from __future__ import annotations

from typing import Literal

from llmops_server.api_ui.models import Range, _Model
from llmops_server.codemap.schema import CodeGraph

# off: LLMOPS_CODE_MAP_ROOT is not set (the default). unreadable: it is set, but the folder is
# missing or cannot be opened. ok: `map` is filled.
CodeMapState = Literal["off", "ok", "unreadable"]


class UnmappedStep(_Model):
    """Something the running app did that matches no part of the code (or more than one)."""

    step_id: str
    kind: Literal["http_server", "task", "llm"]
    title: str
    calls: int
    reason: Literal["not_found", "ambiguous"]


class CodeMapAnswer(_Model):
    app: str
    env: str
    range: Range
    generated_at: float
    state: CodeMapState
    map: CodeGraph | None
    unmapped: list[UnmappedStep]
