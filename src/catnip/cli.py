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
Release = Annotated[
    str | None,
    typer.Argument(metavar="[N|latest|head]", help="Release number or keyword."),
]
BranchOption = Annotated[str | None, typer.Option(help="Follow a branch.")]
TagOption = Annotated[str | None, typer.Option(help="Select a tag by name.")]
CommitOption = Annotated[
    str | None, typer.Option(help="Select a commit by its full hash.")
]


@contextmanager
def _reporting(action: str) -> Generator[None, None, None]:
    """Print expected failures without a traceback and exit with status 1."""
    try:
        yield
    except (ValueError, OSError) as error:
        typer.echo(f"Cannot {action}: {error}", err=True)
        raise typer.Exit(1) from error


def _selector_settings(
    release: str | None, branch: str | None, tag: str | None, commit: str | None
) -> dict[str, object]:
    """Return the selector key given on the command line, if any."""
    number = release is not None and release.isascii() and release.isdigit()
    options = {
        "version": int(release) if release is not None and number else release,
        "branch": branch,
        "tag": tag,
        "commit": commit,
    }
    given: dict[str, object] = {
        key: value for key, value in options.items() if value is not None
    }
    if len(given) > 1:
        raise typer.BadParameter(
            "give only one of N, latest, head, --branch, --tag, or --commit"
        )
    return given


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


def _check_suite(project: Project, alias: str, settings: dict[str, object]) -> str:
    """Fetch and parse a suite before it is saved, and describe its revision."""
    candidate = parse_config({"sources": {alias: settings}})
    source, _ = _git_source(replace(project, config=candidate), alias)
    with snapshots(replace(project, config=candidate)) as (resolved,):
        try:
            load_suite(resolved.root)
        except SuiteError as error:
            raise SuiteError(f"{alias}: {error}") from error
    label = describe(resolved.release or source.selector)
    return f"{label} ({(resolved.commit or '')[:7]})"


@app.command("add")
def add_source(
    alias: Alias,
    git_url: Annotated[str, typer.Argument(help="URL or path of a Git repository.")],
    release: Release = None,
    path: Annotated[
        str, typer.Option(help="Directory of the suite in the repository.")
    ] = ".",
    branch: BranchOption = None,
    tag: TagOption = None,
    commit: CommitOption = None,
) -> None:
    """Add a suite from a Git repository, following its latest release by default.

    If the repository has no releases, offer to follow its default branch.
    """
    selector = _selector_settings(release, branch, tag, commit) or {"version": "latest"}
    with _reporting("add the source"):
        project = load_project(Path.cwd())
        if alias in project.config.sources:
            raise ConfigError(f"{alias}: this alias is already in use")
        settings: dict[str, object] = {
            "git": git_url,
            "path": path,
            **selector,
            "instructions": ["**"],
            "skills": ["*"],
        }
        parse_config({"sources": {alias: settings}})
        url = remote_url(project.root, git_url)
        unreleased = selector == {"version": "latest"} and not list_releases(url)
        if unreleased:
            settings["version"] = "head"
        revision = _check_suite(project, alias, settings)
        if unreleased:
            typer.echo(
                f"{git_url} has no releases, but it has a valid suite at {revision}."
            )
            typer.confirm("Follow head instead?", default=True, abort=True)
        config.add_source(project.root, alias, settings)
    typer.echo(f"Added {alias} at {revision}")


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
    release: Release = None,
    branch: BranchOption = None,
    tag: TagOption = None,
    commit: CommitOption = None,
) -> None:
    """Select the version of a source."""
    given = _selector_settings(release, branch, tag, commit)
    if not given:
        raise typer.BadParameter(
            "give one of N, latest, head, --branch, --tag, or --commit"
        )
    ((key, value),) = given.items()
    with _reporting("select the version"):
        project = load_project(Path.cwd())
        _, url = _git_source(project, alias)
        selector = parse_selector(given)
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
