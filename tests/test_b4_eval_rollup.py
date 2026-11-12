"""review-1 F-026: an eval score counts in the rollup even when its run row is in another batch."""

from __future__ import annotations

from llmops_server.models_ui import minute_rollups
from llmops_server.routing import to_rows
from llmops_server.schemas import parse_event
from tests.conftest import make_events
from tests.test_ui_rollups import count, rollup_sum


def test_score_alone_in_a_batch_is_counted_in_the_minute_rollup(client):
    event = parse_event(next(e for e in make_events("shop") if e["type"] == "eval"))
    run_rows = [r for r in to_rows(event) if r[0] == "eval_runs"]
    score_rows = [r for r in to_rows(event) if r[0] == "eval_scores"]
    writer = client.app.state.writer
    engine = client.app.state.engine
    writer.process(run_rows)  # the batch boundary fell between the two rows
    writer.process(score_rows)
    from llmops_server.models import EvalScore

    assert count(engine, EvalScore) == 1
    assert rollup_sum(engine, minute_rollups, "events", service="shop") == 1
