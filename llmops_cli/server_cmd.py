"""`llmops server`: run the llmops server (ingest + product UI) in this terminal, no Docker.

For a `pip install "llmops-toolkit[cli,server]"` user. Data goes to LLMOPS_DB_URL (default: a
SQLite file in the current folder; set a PostgreSQL URL for anything long-lived). The API key comes
from LLMOPS_API_KEY or `.env`; on first run random API and beacon keys are written to `.env`.
"""

from __future__ import annotations

import importlib.util
import os

import typer

from llmops_cli import stack

SERVER_EXTRA = 'pip install "llmops-toolkit[cli,server]"'


def _run(host: str, port: int) -> None:  # pragma: no cover - the real server, tested in CI
    from llmops_server import serve

    serve.start(host, port)


def _db_label(url: str) -> str:
    return url.split("@")[-1] if "@" in url else url  # never print a password


def server(
    host: str = typer.Option("127.0.0.1", help="Address to listen on (loopback by default)."),
    port: int = typer.Option(8765, help="Port to listen on."),
) -> None:
    """Run the llmops server and the product UI here (no Docker; Ctrl+C stops it)."""
    if importlib.util.find_spec("uvicorn") is None or importlib.util.find_spec("fastapi") is None:
        typer.secho(f"error: the server is not installed. Run: {SERVER_EXTRA}", fg="red", err=True)
        raise typer.Exit(1)
    stack.load_dotenv()
    from llmops_server import serve
    from llmops_server.config import ServerSettings

    serve.check_bind(host, serve.remote_ok(ServerSettings()))  # no password: loopback only (D4)
    if not os.getenv("LLMOPS_API_KEY") or not os.getenv("LLMOPS_BEACON_KEY"):
        added = stack.ensure_env_file()
        stack.load_dotenv()
        if added:
            typer.echo(f"{stack.ENV_FILE.resolve()}: added {', '.join(added)} (random values)")
    db = os.getenv("LLMOPS_DB_URL") or ServerSettings.model_fields["db_url"].default
    typer.echo(f"llmops server on http://{host}:{port}/  (database: {_db_label(db)})")
    typer.echo("open that address: the Setup screen shows the two lines for your app")
    _run(host, port)
