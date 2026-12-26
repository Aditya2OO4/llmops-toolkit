"""Write docs/ui-api/openapi.json: the OpenAPI schema of the UI read API (/api/v1 only), and
docs/code-map.schema.json: the JSON Schema of the code map (`llmops map scan`, schema_version 1).

ui/ generates its TypeScript types from this file (`npm run gen:api`), so the UI build needs no
running server. tests/test_ui_api.py fails when the committed file is out of date.
    python scripts/export_ui_openapi.py
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI

from llmops_server.api_ui.advanced import router as advanced_router
from llmops_server.api_ui.alerts import router as alerts_router
from llmops_server.api_ui.auth import router as auth_router
from llmops_server.api_ui.code_map import router as code_map_router
from llmops_server.api_ui.guard import router as guard_router
from llmops_server.api_ui.map import router as map_router
from llmops_server.api_ui.router import router

OUT = Path(__file__).resolve().parent.parent / "docs" / "ui-api" / "openapi.json"
CODE_MAP_OUT = OUT.parent.parent / "code-map.schema.json"


def schema() -> dict:
    app = FastAPI(title="llmops UI read API", version="1")
    app.include_router(router)
    app.include_router(advanced_router)
    app.include_router(guard_router)
    app.include_router(alerts_router)
    app.include_router(map_router)
    app.include_router(code_map_router)
    app.include_router(auth_router)
    return app.openapi()


def render() -> str:
    return json.dumps(schema(), indent=2, sort_keys=True) + "\n"


def render_code_map() -> str:
    from llmops_server.codemap.schema import CodeGraph

    return json.dumps(CodeGraph.model_json_schema(by_alias=True), indent=2, sort_keys=True) + "\n"


if __name__ == "__main__":
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(render(), encoding="utf-8", newline="\n")
    CODE_MAP_OUT.write_text(render_code_map(), encoding="utf-8", newline="\n")
    print(f"wrote {OUT} and {CODE_MAP_OUT}")
