"""Command line interface for Catnip."""

from importlib.metadata import version
from pathlib import Path

import typer

from catnip.config import ConfigError, initialize

app = typer.Typer(no_args_is_help=True, add_completion=False)


@app.callback()
def main() -> None:
    """Share coding agent instructions and skills across projects."""


@app.command("version")
def show_version() -> None:
    """Print the installed CLI version."""
    typer.echo(version("catnip"))


@app.command("init")
def init_project() -> None:
    """Initialize the current directory as a Catnip consumer."""
    try:
        path = initialize(Path.cwd())
    except (ConfigError, OSError) as error:
        typer.echo(f"Cannot initialize Catnip: {error}", err=True)
        raise typer.Exit(1) from error
    typer.echo(f"Catnip project ready at {path}")
