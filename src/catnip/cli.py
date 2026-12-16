"""Command-line entry point for Catnip."""

from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import replace
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated

import typer

from catnip import config
from catnip.config import ConfigError, initialize, load_project
from catnip.git import GitError, fetch_snapshot, remote_url
from catnip.models import Commit, GitSource, Project
from catnip.releases import describe, list_releases, resolve
from catnip.snapshots import snapshots
from catnip.suite import SuiteError, load_suite
from catnip.validation import parse_config, parse_selector

app = typer.Typer(no_args_is_help=True, add_completion=False)

Alias = Annotated[str, typer.Argument(help="Name of the source in this project.")]


@contextmanager
def _reporting(action: str) -> Generator[None, None, None]:
    """Print expected failures without a traceback and exit with status 1."""
    try:
        yield
    except (ValueError, OSError) as error:
        typer.echo(f"Cannot {action}: {error}", err=True)
        raise typer.Exit(1) from error


def _git_source(project: Project, alias: str) -> tuple[GitSource, str]:
    """Return a Git source and the URL to reach it from any directory."""
    source = project.config.sources.get(alias)
    if source is None:
        raise ConfigError(f"{alias}: no such source in .catnip/config.toml")
    if not isinstance(source, GitSource):
        raise ConfigError(
            f"{alias}: a local source has no versions. To select one, replace local"
            " with git and the path of a clone"
        )
    return source, remote_url(project.root, source.git)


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
    with _reporting("initialize Catnip"):
        path = initialize(Path.cwd())
    typer.echo(f"Catnip project ready at {path}")


@app.command("versions")
def list_versions(alias: Alias) -> None:
    """List a source's releases and mark the current selection."""
    with _reporting("list versions"):
        source, url = _git_source(load_project(Path.cwd()), alias)
        releases = sorted(list_releases(url).items(), reverse=True)
        rows = [(f"v{number}", commit) for number, commit in releases]
        try:
            rows.append(("head", resolve(url, "head").commit))
        except GitError:
            pass  # An empty repository has no default branch.
        selector = source.selector
        try:
            resolved = resolve(url, selector)
            commit = resolved.commit
            selected = describe(resolved.release or selector)
        except GitError:
            commit = "not found"
            selected = describe(selector)
    if isinstance(selector, Commit):
        selected = "commit"
    if selected not in dict(rows):
        rows.append((selected, commit))
    width = max(len(label) for label, _ in rows)
    for label, commit in rows:
        mark = "*" if label == selected else " "
        note = " (latest)" if label == selected and selector == "latest" else ""
        typer.echo(f"{mark} {label:<{width}}  {commit}{note}")


@app.command("add")
def add_source(
    alias: Alias,
    git_url: Annotated[str, typer.Argument(help="URL or path of a Git repository.")],
    path: Annotated[
        str, typer.Option(help="Directory of the suite in the repository.")
    ] = ".",
) -> None:
    """Add a suite from a Git repository, following its latest release."""
    with _reporting("add the source"):
        project = load_project(Path.cwd())
        if alias in project.config.sources:
            raise ConfigError(f"{alias}: this alias is already in use")
        settings = {
            "git": git_url,
            "path": path,
            "version": "latest",
            "instructions": ["**"],
            "skills": ["*"],
        }
        candidate = parse_config({"sources": {alias: settings}})
        with snapshots(replace(project, config=candidate)) as (resolved,):
            try:
                load_suite(resolved.root)
            except SuiteError as error:
                raise SuiteError(f"{alias}: {error}") from error
        config.add_source(project.root, alias, settings)
    typer.echo(f"Added {alias} at v{resolved.release}")


@app.command("remove")
def remove_source(alias: Alias) -> None:
    """Remove a source from the project."""
    with _reporting("remove the source"):
        project = load_project(Path.cwd())
        if alias not in project.config.sources:
            raise ConfigError(f"{alias}: no such source in .catnip/config.toml")
        config.remove_source(project.root, alias)
    typer.echo(f"Removed {alias}")


@app.command("use")
def use_version(
    alias: Alias,
    release: Annotated[
        str | None,
        typer.Argument(metavar="[N|latest|head]", help="Release number or keyword."),
    ] = None,
    branch: Annotated[str | None, typer.Option(help="Follow a branch.")] = None,
    tag: Annotated[str | None, typer.Option(help="Select a tag by name.")] = None,
    commit: Annotated[
        str | None, typer.Option(help="Select a commit by its full hash.")
    ] = None,
) -> None:
    """Select the version of a source."""
    number = release is not None and release.isascii() and release.isdigit()
    options = {
        "version": int(release) if release is not None and number else release,
        "branch": branch,
        "tag": tag,
        "commit": commit,
    }
    given = {key: value for key, value in options.items() if value is not None}
    if len(given) != 1:
        raise typer.BadParameter(
            "give exactly one of N, latest, head, --branch, --tag, or --commit"
        )
    ((key, value),) = given.items()
    with _reporting("select the version"):
        project = load_project(Path.cwd())
        _, url = _git_source(project, alias)
        selector = parse_selector(dict(given))
        try:
            resolved = resolve(url, selector)
            if isinstance(selector, Commit):
                # A remote does not list every commit, so fetch it to check it.
                with TemporaryDirectory(prefix="catnip-") as into:
                    fetch_snapshot(url, resolved.ref, [], Path(into))
        except GitError as error:
            raise GitError(f"{alias}: {error}") from error
        config.select_version(project.root, alias, key, value)
    typer.echo(f"{alias} now uses {describe(selector)} ({resolved.commit[:7]})")
