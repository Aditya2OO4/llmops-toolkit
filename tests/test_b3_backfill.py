"""review-1 F-012: a manual backfill must not erase rollup history that raw rows no longer cover."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from llmops_server import backfill as bf
from llmops_server.models_ui import minute_rollups
from tests.test_ui_rollups import http_span, post, rollup_sum

NOW = datetime(2025, 10, 9, 12, 0, 30, tzinfo=timezone.utc)


def seed_old_bucket(engine, days_ago: float) -> datetime:
    """A rollup row whose raw rows were purged long ago (rollups live 90 days, spans 7)."""
    when = (NOW - timedelta(days=days_ago)).replace(second=0, microsecond=0)
    cols = {
        c.name: 0 for c in minute_rollups.columns if c.name not in ("service", "env", "bucket_ts")
    }
    with engine.begin() as conn:
        conn.execute(
            minute_rollups.insert(),
            {"service": "shop", "env": "test", "bucket_ts": when, **cols, "requests": 40},
        )
    return when


def test_covered_since_is_the_shortest_retention_rounded_up_to_a_minute():
    since = bf.covered_since(7, 90, 7, now=NOW)
    assert since == datetime(2025, 10, 2, 12, 1, tzinfo=timezone.utc)
    assert bf.covered_since(7, 3, 7, now=NOW) == datetime(2025, 10, 6, 12, 1, tzinfo=timezone.utc)


def test_backfill_since_keeps_buckets_older_than_the_raw_data(client):
    post(client, [http_span(i) for i in range(1, 4)])  # raw spans at T0 (October 2025)
    engine = client.app.state.engine
    old = seed_old_bucket(engine, days_ago=30)
    before = rollup_sum(engine, minute_rollups, "requests")
    assert before == 43

    since = datetime.fromtimestamp(1_760_000_000, timezone.utc) - timedelta(hours=1)
    bf.backfill(engine, since)

    assert rollup_sum(engine, minute_rollups, "requests", bucket_ts=old) == 40  # history kept
    assert rollup_sum(engine, minute_rollups, "requests") == before  # recent buckets: same totals


def test_backfill_since_does_not_double_count_the_rebuilt_range(client):
    post(client, [http_span(i) for i in range(1, 4)])
    engine = client.app.state.engine
    since = datetime.fromtimestamp(1_760_000_000, timezone.utc) - timedelta(hours=1)
    for _ in range(2):
        bf.backfill(engine, since)
        assert rollup_sum(engine, minute_rollups, "requests") == 3


def test_full_backfill_still_rebuilds_everything(client):
    """The startup path (empty rollups) keeps rebuilding from all raw rows."""
    post(client, [http_span(1)])
    engine = client.app.state.engine
    seed_old_bucket(engine, days_ago=30)
    bf.backfill(engine)
    assert rollup_sum(engine, minute_rollups, "requests") == 1
