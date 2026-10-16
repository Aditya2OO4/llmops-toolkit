"""llmops CLI entry point."""

from __future__ import annotations

import subprocess
from pathlib import Path

import typer

import llmops_toolkit

app = typer.Typer(help="llmops-toolkit: monitoring and evaluation for LLM backends.")


def _compose_cmd(*args: str) -> list[str]:
    cmd = ["docker", "compose"]
    if Path(".env").exists():
        cmd += ["--env-file", ".env"]
    return [*cmd, "-f", "docker/docker-compose.yml", *args]


@app.callback()
def _root() -> None:
    """llmops-toolkit command line."""


@app.command()
def version() -> None:
    """Print the installed version."""
    typer.echo(llmops_toolkit.__version__)


@app.command()
def up() -> None:
    """Start the local stack (Postgres, Prometheus, Loki, Grafana, ingest server)."""
    code = subprocess.call(_compose_cmd("up", "-d", "--build", "--wait", "--wait-timeout", "180"))
    raise typer.Exit(code)


@app.command()
def down(volumes: bool = typer.Option(False, "--volumes", "-v", help="Also delete data.")) -> None:
    """Stop the local stack."""
    args = ["down", *(["-v"] if volumes else [])]
    raise typer.Exit(subprocess.call(_compose_cmd(*args)))
