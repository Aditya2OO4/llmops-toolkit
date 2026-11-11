"""llmops CLI entry point: up, down, init, doctor, demo, eval run|compare, version."""

from __future__ import annotations

import typer

import llmops_toolkit
from llmops_cli import stack
from llmops_cli.demo import demo
from llmops_cli.doctor import doctor
from llmops_cli.eval_cmd import eval_app
from llmops_cli.init_cmd import init

app = typer.Typer(help="llmops-toolkit: monitoring and evaluation for LLM backends.")
app.add_typer(eval_app, name="eval")
app.command()(init)
app.command()(doctor)
app.command()(demo)


@app.callback()
def _root() -> None:
    """llmops-toolkit command line."""


@app.command()
def version() -> None:
    """Print the installed version."""
    typer.echo(llmops_toolkit.__version__)


@app.command()
def up(
    demo: bool = typer.Option(False, "--demo", help="Also start Redis, Celery worker, fake LLM."),
    advanced: bool = typer.Option(
        False, "--advanced", help="Also start Prometheus, Loki and Grafana (for power users)."
    ),
) -> None:
    """Start the local stack: Postgres and the llmops server (the UI is at its address).

    Creates `.env` with random passwords and API key on first run.
    """
    raise typer.Exit(stack.up(demo=demo, advanced=advanced))


@app.command()
def backfill() -> None:
    """Rebuild the product UI's summary tables from stored data (safe to run again)."""
    raise typer.Exit(stack.backfill())


@app.command()
def down(volumes: bool = typer.Option(False, "--volumes", "-v", help="Also delete data.")) -> None:
    """Stop the local stack."""
    raise typer.Exit(stack.down(volumes))


if __name__ == "__main__":
    app()
