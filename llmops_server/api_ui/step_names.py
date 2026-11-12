"""Span kind -> the sentence people read (docs/PRODUCT_UX.md Section 8), shared by the request
story and the App map so the two screens can never disagree."""

from __future__ import annotations

STEP_NAMES = {
    "http_server": "Your app received the request",
    "db": "Looked something up in the database",
    "redis": "Used the cache or queue",
    "http_client": "Called another service",
    "llm": "Asked the AI model",
    "task": "Ran a background job",
}
# On the request story an `internal` step is shown by the name its author gave it; on the map it
# needs a sentence of its own.
MAP_KIND_LABELS = {**STEP_NAMES, "internal": "Ran a step in your code"}
