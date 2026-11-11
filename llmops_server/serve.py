"""Run the server: `python -m llmops_server.serve --host H --port P` (Docker, `llmops server`).

Refuses a non-loopback bind unless LLMOPS_ALLOW_REMOTE_UI=true (review-1 F-006, D4): the alpha has
no login, so the screens must not be reachable from other machines by accident.
"""

from __future__ import annotations

import argparse
import sys

from llmops_server.local_only import is_loopback

LOCAL_NAMES = ("localhost",)
REFUSED = (
    "llmops: refusing to listen on {host}: the screens have no login yet, so anyone who can reach "
    "this address could read your data and the API key. Use --host 127.0.0.1 (and an SSH tunnel), "
    "or set LLMOPS_ALLOW_REMOTE_UI=true if your own access control sits in front of it."
)


def check_bind(host: str, allow_remote: bool) -> None:
    if host in LOCAL_NAMES or is_loopback(host) or allow_remote:
        return
    print(REFUSED.format(host=host), file=sys.stderr)
    raise SystemExit(1)


def start(host: str, port: int) -> None:  # pragma: no cover - the real server, tested in CI
    import uvicorn

    # No access log: it prints every caller's IP (F-004). Proxy headers are trusted only from
    # FORWARDED_ALLOW_IPS (uvicorn's setting; default 127.0.0.1), e.g. Caddy in the prod stack.
    uvicorn.run(
        "llmops_server.main:app", host=host, port=port, access_log=False, proxy_headers=True
    )


def run(host: str, port: int) -> None:
    from llmops_server.config import ServerSettings

    check_bind(host, ServerSettings().allow_remote_ui)
    start(host, port)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m llmops_server.serve")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    run(args.host, args.port)


if __name__ == "__main__":
    main()
