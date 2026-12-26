"""`llmops map scan <dir>`: print the code map JSON of a folder (docs/APP_MAP.md Part 2).

Reads the folder with `ast` only: the code is never imported or run, nothing is written, and no
server is needed. Same `schema_version` 1 JSON as the server's code map (without `runtime`).
"""

from __future__ import annotations

from pathlib import Path

import typer

map_app = typer.Typer(
    help="Read your code and list what it contains (never runs it).", no_args_is_help=True
)


@map_app.command("scan")
def scan_cmd(
    directory: Path = typer.Argument(..., help="The folder of Python code to read."),
    include_tests: bool = typer.Option(
        False, "--include-tests", help="Also read tests/ and test_*.py."
    ),
    max_files: int = typer.Option(5000, min=1, help="Stop after this many Python files."),
    max_file_kb: int = typer.Option(1024, min=1, help="Skip files larger than this."),
    time_budget: float = typer.Option(10.0, min=0.1, help="Seconds; then a partial map."),
) -> None:
    """Print the routes, tasks, AI calls, databases and outside calls found in DIRECTORY."""
    from llmops_server.codemap import Options, scan  # stdlib + pydantic only

    if not directory.is_dir():
        typer.echo(f"Not a folder: {directory}", err=True)
        raise typer.Exit(2)
    options = Options(include_tests, max_files, max_file_kb * 1024, time_budget)
    typer.echo(scan(directory, options).model_dump_json(by_alias=True, indent=2))
