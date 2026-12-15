"""`llmops password`: set the password for the screens; from then on everyone signs in.

Only a scrypt hash is stored (LLMOPS_UI_PASSWORD_HASH in `.env`); the password itself is never
written anywhere. `--print` shows the line instead, for a server that runs in Docker or elsewhere.
"""

from __future__ import annotations

import typer

from llmops_cli import stack
from llmops_server import ui_auth

NAME = "LLMOPS_UI_PASSWORD_HASH"


def password(
    print_only: bool = typer.Option(
        False, "--print", help="Print the .env line instead of saving it (Docker, another machine)."
    ),
    off: bool = typer.Option(False, "--off", help="Remove the password: no sign-in, local only."),
) -> None:
    """Set the password for the screens. Everyone signs in once it is set."""
    if off:
        removed = stack.set_env_value(NAME, None)
        typer.echo(f"{stack.ENV_FILE}: password removed." if removed else "No password was set.")
        typer.echo("Restart the server: the screens answer this computer only, with no sign-in.")
        return
    secret = typer.prompt("New password for the screens", hide_input=True, confirmation_prompt=True)
    if len(secret) < ui_auth.MIN_LENGTH:
        typer.secho(
            f"error: use at least {ui_auth.MIN_LENGTH} characters.", fg="red", err=True
        )  # fmt: skip
        raise typer.Exit(1)
    line_value = ui_auth.hash_password(secret)
    if print_only:
        typer.echo(f"{NAME}={line_value}")
        return
    stack.set_env_value(NAME, line_value)
    typer.echo(f"{stack.ENV_FILE.resolve()}: password saved (only its hash).")
    typer.echo("Restart the server: everyone signs in with this password, here and remotely.")
