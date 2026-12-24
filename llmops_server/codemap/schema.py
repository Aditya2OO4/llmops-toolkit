"""The code map JSON, `schema_version` 1 (docs/APP_MAP.md Part 2). A contract: change it only with
a version bump and tests. `llmops map scan` prints exactly this; the API puts it under `map`.

docs/code-map.schema.json is generated from `CodeGraph`; a test keeps it in sync.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = 1
MAX_SUMMARY = 300
NodeType = Literal["route", "task", "function", "llm_call", "datastore", "external_http"]
NODE_TYPES: tuple[NodeType, ...] = (
    "route",
    "task",
    "function",
    "llm_call",
    "datastore",
    "external_http",
)
EdgeType = Literal["calls", "enqueues", "uses"]
# seen: it ran in the range. never_seen: the running app could have shown it, and did not.
# not_tracked: the toolkit cannot see it (an AI call outside @lo.track_llm). no_data: nothing of
# this kind came from the running app in the range, so nothing can be said. not_joinable: the
# running app records no identity for it (functions, databases, outside calls), or the match was
# ambiguous (`reason` says which).
RuntimeStatus = Literal["seen", "never_seen", "not_tracked", "no_data", "not_joinable"]
# no_identity: the running app records no code location for this type. ambiguous: more than one
# part matched one step (or the other way round), so none is claimed. not_wrapped: an AI call
# outside lo.track_llm. kind_missing: no step of this kind in the range (FastAPI or Celery may not
# be instrumented). no_app_data: nothing at all from this app in the range.
RuntimeReason = Literal["no_identity", "ambiguous", "not_wrapped", "kind_missing", "no_app_data"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CodeNodeRuntime(_Model):
    """What the running app did, joined from the App map step tables. Null in `llmops map scan`."""

    status: RuntimeStatus
    reason: RuntimeReason | None = None  # why there are no numbers
    step_id: str | None = None
    calls: int = 0
    failed: int = 0
    failed_ratio: float = 0.0
    typical_ms: float | None = None  # middle of the timings (histogram estimate)
    slow_ms: float | None = None  # 19 in 20 calls were faster (histogram estimate)
    cost_usd: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0


class CodeNode(_Model):
    id: str  # stable: module path + qualname (plus the route for routes)
    type: NodeType
    label: str
    file: str | None = None  # relative to the scanned folder
    line: int | None = Field(default=None, ge=1)
    summary: str = Field(max_length=MAX_SUMMARY)
    summary_source: Literal["docstring", "generated"]
    function: str | None = None  # module path + qualname of the code behind it
    method: str | None = None  # route
    path: str | None = None  # route: full path with every prefix that could be followed
    path_complete: bool | None = None  # route: false when a prefix could not be followed
    task_name: str | None = None  # task: the name Celery uses
    provider: str | None = None  # llm_call
    tracked: bool | None = None  # llm_call: inside a function wrapped by lo.track_llm
    library: str | None = None  # datastore, external_http
    lines: list[int] = Field(default_factory=list, max_length=50)  # llm_call: every call place
    runtime: CodeNodeRuntime | None = None


class CodeEdge(_Model):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    from_: str = Field(alias="from")
    to: str
    type: EdgeType


class CodeWarning(_Model):
    file: str  # relative to the scanned folder; "" for the whole scan
    message: str


class CodeStats(_Model):
    files_scanned: int
    files_skipped: int  # ignored for size, a link outside the folder, or a read/parse problem
    unresolved_calls: int  # calls that could not be followed (dynamic); never guessed
    nodes_by_type: dict[str, int]
    edges: int
    truncated: bool  # a limit (files, nodes or time) was hit: the map is partial
    include_tests: bool


class CodeGraph(_Model):
    schema_version: Literal[1] = SCHEMA_VERSION
    root: str  # the scanned folder's own name, never an absolute path
    nodes: list[CodeNode]
    edges: list[CodeEdge]
    warnings: list[CodeWarning]
    stats: CodeStats
