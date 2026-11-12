"""Decides what to send and when, then sends it. Runs in a background thread like InsightsJob.

Rules (docs/GUARD.md Section 7):
- Only findings that are open, not snoozed and first seen after alerts were turned on.
- `action` and `look` go out as soon as found; `fyi` waits for one daily digest.
- Quiet hours hold immediate messages until they end (optionally letting `action` through).
- Each finding is sent once per channel. A failed send is retried every few minutes, then dropped.
Nothing here can block or change a visitor's request: it only reads findings and sends messages.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from typing import Any

import httpx
from sqlalchemy import Connection, Engine

from llmops_server import locks
from llmops_server.config import ServerSettings
from llmops_server.insights import store as insights_store
from llmops_server.notify import channels, render, store
from llmops_server.notify.store import Settings
from llmops_server.ui_view import epoch

log = logging.getLogger("llmops_server")
DAY = 86_400.0
RETRY_AFTER_S = 300.0


def in_quiet_hours(s: Settings, now: float) -> bool:
    if not s.quiet_enabled or s.quiet_start == s.quiet_end:
        return False
    hour = int((now + s.utc_offset_min * 60) % DAY // 3600)
    if s.quiet_start < s.quiet_end:
        return s.quiet_start <= hour < s.quiet_end
    return hour >= s.quiet_start or hour < s.quiet_end  # the window crosses midnight


def digest_due_at(s: Settings, now: float) -> float | None:
    """When today's digest became due (None if that hour has not come yet in the owner's day)."""
    local = now + s.utc_offset_min * 60
    due = local - local % DAY + s.digest_hour * 3600 - s.utc_offset_min * 60
    return due if now >= due else None


def candidates(conn: Connection, s: Settings, now: float) -> list[Any]:
    if s.enabled_since is None:
        return []
    rows = [
        r
        for r in insights_store.visible(conn, s.app, s.env, now)
        if epoch(r.first_seen) >= s.enabled_since
    ]
    if s.scope == "guard":
        rows = [r for r in rows if r.rule_id.startswith("GUARD-")]
    return sorted(rows, key=lambda r: epoch(r.first_seen))


def active_channels(s: Settings, cfg: ServerSettings) -> list[str]:
    found = ["webhook"] if s.webhook_url else []
    return found + (["email"] if s.emails and channels.email_available(cfg) else [])


def deliver(
    channel: str,
    s: Settings,
    kind: str,
    rows: list[Any],
    cfg: ServerSettings,
    now: float,
    client: httpx.Client | None = None,
) -> str:
    """Send one message on one channel; returns an error sentence or ''."""
    if channel == "webhook":
        body = render.payload(s.app, s.env, kind, rows, cfg.public_url, now)
        return channels.send_webhook(s.webhook_url, s.webhook_secret, body, cfg, client)
    subject = render.subject(s.app, kind, rows)
    text = render.email_text(s.app, s.env, kind, rows, cfg.public_url)
    return channels.send_email(s.emails, subject, text, cfg)


def plan(
    conn: Connection, s: Settings, channel: str, cfg: ServerSettings, now: float
) -> list[tuple[str, list[Any]]]:
    """[(kind, findings)] to send on this channel right now."""
    rows = candidates(conn, s, now)
    done = store.settled(conn, [r.id for r in rows], channel, cfg.notify_max_attempts, now)
    todo = [r for r in rows if r.id not in done]
    out: list[tuple[str, list[Any]]] = []
    quiet = in_quiet_hours(s, now)
    instant = [r for r in todo if r.severity != "fyi"]
    if quiet:
        instant = [r for r in instant if r.severity == "action" and s.quiet_allow_action]
    if instant:
        out.append(("immediate", instant))
    due = digest_due_at(s, now)
    fyi = [r for r in todo if r.severity == "fyi"]
    if fyi and due is not None and store.last_digest(conn, s.app, s.env, channel) < due:
        out.append(("digest", fyi))
    return out


def run_once(
    engine: Engine,
    cfg: ServerSettings,
    now: float,
    client: httpx.Client | None = None,
) -> int:
    """One round over every app/env with alerts on; returns how many messages were sent."""
    with engine.connect() as conn:
        all_settings = store.enabled_all(conn)
    sent = 0
    for s in all_settings:
        for channel in active_channels(s, cfg):
            try:
                with engine.connect() as conn:
                    todo = plan(conn, s, channel, cfg, now)
                for kind, rows in todo:
                    error = deliver(channel, s, kind, rows, cfg, now, client)
                    with engine.begin() as conn:
                        for r in rows:
                            store.record(conn, s.app, s.env, r.id, channel, kind, error, now)
                    sent += 0 if error else 1
                    if error:
                        log.warning("alert to %s for %s failed: %s", channel, s.app, error)
            except Exception as exc:  # noqa: BLE001 - one broken channel never stops the others
                log.warning("alerts for %s/%s failed: %s", s.app, s.env, exc)
    return sent


class NotifyJob:
    """Background thread: look for something to send every `interval_s` seconds."""

    def __init__(
        self,
        engine: Engine,
        cfg: ServerSettings,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.engine, self.cfg, self.clock = engine, cfg, clock
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="llmops-notify", daemon=True)

    def start(self) -> None:
        if self.cfg.notify_interval_s > 0:
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                with locks.advisory_lock(self.engine, locks.NOTIFY) as got:
                    if got:  # a second server process would send every alert again
                        run_once(self.engine, self.cfg, self.clock())
            except Exception as exc:  # noqa: BLE001 - try again next round
                log.warning("alert round failed: %s", exc)
            self._stop.wait(self.cfg.notify_interval_s)
