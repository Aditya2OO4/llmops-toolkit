"""llmops CLI entry point."""

from __future__ import annotations

import typer

import llmops_toolkit

app = typer.Typer(help="llmops-toolkit: monitoring and evaluation for LLM backends.")


@app.callback()
def _root() -> None:
    """llmops-toolkit command line."""


@app.command()
def version() -> None:
    """Print the installed version."""
    typer.echo(llmops_toolkit.__version__)
