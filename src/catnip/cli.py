"""Command line interface for Catnip."""

from importlib.metadata import version

import typer

app = typer.Typer(no_args_is_help=True, add_completion=False)


@app.callback()
def main() -> None:
    """Share coding agent instructions and skills across projects."""


@app.command("version")
def show_version() -> None:
    """Print the installed CLI version."""
    typer.echo(version("catnip"))
