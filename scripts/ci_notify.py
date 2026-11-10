"""G3 stack checks (docs/CI_GATES.md "Guard gates"): alerts are off until turned on; a burst
reaches a capture webhook exactly once with a valid signature; quiet hours hold the message until
they end; normal traffic sends nothing; the test button works.

The capture webhook runs on the CI host. The server container reaches it as host.docker.internal
(extra_hosts in docker-compose.yml); .env.ci sets LLMOPS_NOTIFY_ALLOW_PRIVATE=true for that.
Real email is proven only by unit tests with a stand-in SMTP server.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
from ci_guard import PERSON, ROUTE, SCRIPT
from ci_lib import SERVER, check
from ci_ui3 import DemoApp, _once

APP, ENV, SECRET = "demo", "notify", "ci-secret"
NORMAL, BURST = 10, 400
ARRIVES_S, QUIET_S = 120.0, 40.0
PATH = f"{SERVER}/api/v1/apps/{APP}/alerts"


class Receiver:
    """A webhook on the CI host that remembers every message it gets."""

    def __init__(self) -> None:
        self.messages: list[tuple[dict, bytes]] = []
        box = self.messages

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802 - http.server API
                body = self.rfile.read(int(self.headers.get("content-length", 0)))
                box.append((dict(self.headers), body))
                self.send_response(200)
                self.end_headers()

            def log_message(self, *args: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("0.0.0.0", 0), Handler)  # noqa: S104 - the container must reach it
        self.url = f"http://host.docker.internal:{self.server.server_port}/hook"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def kinds(self) -> list[str]:
        return [json.loads(body)["kind"] for _, body in self.messages]

    def close(self) -> None:
        self.server.shutdown()


def _settings(url: str, **over: object) -> dict:
    body = {"enabled": True, "webhook_url": url, "webhook_secret": SECRET, "scope": "guard"}
    return body | over


def _put(body: dict) -> str | None:
    r = httpx.put(PATH, params={"env": ENV}, json=body, timeout=10)
    return None if r.status_code == 200 else f"PUT alerts: HTTP {r.status_code} {r.text[:200]}"


def _default_off() -> str | None:
    r = httpx.get(PATH, params={"env": ENV}, timeout=10)
    body = r.json()
    if body["enabled"] or body["webhook_set"]:
        return f"alerts are not off by default: {body}"
    print("  alerts are off by default; no webhook, no emails")
    return None


def _test_button(rx: Receiver) -> str | None:
    if error := _put(_settings(rx.url, enabled=False)):
        return error
    r = httpx.post(f"{PATH}/test", params={"env": ENV}, timeout=20)
    if r.status_code != 200 or not all(x["ok"] for x in r.json()["results"]):
        return f"test message: HTTP {r.status_code} {r.text[:200]}"
    if rx.kinds() != ["test"]:
        return f"the receiver got {rx.kinds()}, expected one test message"
    print("  the test button reached the webhook (alerts were still off)")
    rx.messages.clear()
    return None


def _normal(rx: Receiver) -> str | None:
    if error := _put(_settings(rx.url)):
        return error
    with DemoApp(env=ENV) as app:
        for i in range(NORMAL):
            app.get(ROUTE, params={"order": i}, headers=PERSON)
    time.sleep(QUIET_S)
    if rx.messages:
        return f"normal traffic sent {rx.kinds()}"
    print(f"  {NORMAL} normal requests: nothing sent in {QUIET_S:.0f} s")
    return None


def _burst_held_then_sent(rx: Receiver) -> str | None:
    hour = time.gmtime().tm_hour
    held = _settings(rx.url, quiet_enabled=True, quiet_start=hour, quiet_end=(hour + 2) % 24)
    if error := _put(held):
        return error
    with DemoApp(env=ENV) as app:
        for i in range(BURST):
            app.get(ROUTE, params={"order": i}, headers=SCRIPT)
    print(f"  sent a scripted burst of {BURST} requests during quiet hours")
    start = time.monotonic()
    while time.monotonic() - start < ARRIVES_S:  # wait for the finding itself
        found = httpx.get(
            f"{SERVER}/api/v1/apps/{APP}/insights",
            params={"env": ENV, "status": "open", "limit": 100},
            timeout=10,
        ).json()["items"]
        if any(i["rule_id"] == "GUARD-001" for i in found):
            break
        time.sleep(2)
    else:
        return f"no GUARD-001 within {ARRIVES_S:.0f} s"
    time.sleep(QUIET_S)
    if rx.messages:
        return f"a message went out during quiet hours: {rx.kinds()}"
    print(f"  GUARD-001 is open and nothing was sent during quiet hours ({QUIET_S:.0f} s)")
    if error := _put(_settings(rx.url)):  # quiet hours off
        return error
    start = time.monotonic()
    while time.monotonic() - start < ARRIVES_S and not rx.messages:
        time.sleep(2)
    if not rx.messages:
        return f"no message within {ARRIVES_S:.0f} s after quiet hours ended"
    print(f"  the message arrived {time.monotonic() - start:.0f} s after quiet hours ended")
    return None


def _message_is_right(rx: Receiver) -> str | None:
    headers, body = rx.messages[0]
    want = "sha256=" + hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
    got = {k.lower(): v for k, v in headers.items()}.get("x-llmops-signature")
    if got != want:
        return f"signature {got!r}, expected {want!r}"
    data = json.loads(body)
    rules = [i["rule_id"] for i in data["items"]]
    if data["kind"] != "immediate" or "GUARD-001" not in rules or data["app"] != APP:
        return f"unexpected message: kind={data['kind']} rules={rules}"
    if "bot" in json.dumps(data["items"]).lower().replace("robot", ""):
        return "the message calls someone a bot"
    print(f"  signature valid; {data['items'][0]['title']!r}; rules {rules}")
    return None


def _exactly_once(rx: Receiver) -> str | None:
    time.sleep(QUIET_S)
    if len(rx.messages) != 1:
        return f"expected exactly one message, got {len(rx.messages)}: {rx.kinds()}"
    log = httpx.get(f"{PATH}/log", params={"env": ENV}, timeout=10).json()["items"]
    if not any(i["kind"] == "immediate" and i["ok"] for i in log):
        return f"the send log has no successful send: {log}"
    print("  still exactly one message after another 40 s; the send log shows it")
    return None


def run() -> None:
    rx = Receiver()
    try:
        check("alerts: off by default", _once(_default_off))
        check("alerts: the test button reaches the webhook", _once(lambda: _test_button(rx)))
        check("alerts: normal traffic sends nothing", _once(lambda: _normal(rx)))
        check(
            "alerts: a burst is held in quiet hours, then sent",
            _once(lambda: _burst_held_then_sent(rx)),
        )
        check(
            "alerts: the message is signed, plain, and about GUARD-001",
            _once(lambda: _message_is_right(rx)),
        )
        check("alerts: it is sent exactly once", _once(lambda: _exactly_once(rx)))
    finally:
        rx.close()
