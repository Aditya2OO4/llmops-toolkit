"""Console entry point: a one-line hint instead of a traceback when the `cli` extra is missing."""

from __future__ import annotations

import sys

CLI_EXTRA = 'pip install "llmops-toolkit[cli]"'


def main() -> None:
    try:
        from llmops_cli.main import app
    except ModuleNotFoundError as exc:
        if exc.name not in ("typer", "click"):
            raise
        print(f"llmops: the command line needs typer. Run: {CLI_EXTRA}", file=sys.stderr)
        raise SystemExit(1) from None
    app()
