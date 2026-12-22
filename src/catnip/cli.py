"""Command-line entry point for Catnip."""

from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import replace
from importlib.metadata import version as installed_version
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated

import typer

from catnip import config
from catnip.config import ConfigError, initialize, load_project
from catnip.git import GitError, fetch_snapshot, remote_url
from catnip.models import Agent, Commit, GitSource, Project, Selector
from catnip.refs import describe, resolve
from catnip.snapshots import snapshots
from catnip.suite import SuiteError, load_suite, validate_suite
from catnip.sync import (
    SyncResult,
    clean_project,
    diff_project,
    format_diff,
    project_status,
    sync_from_disk,
)
from catnip.validation import parse_config, parse_selector

app = typer.Typer(no_args_is_help=True, add_completion=False)

Alias = Annotated[str, typer.Argument(help="Name of the source in this project.")]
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
    version: str | None, branch: str | None, tag: str | None, commit: str | None
) -> dict[str, object]:
    """Return the selector key given on the command line, defaulting to none."""
    options = {"version": version, "branch": branch, "tag": tag, "commit": commit}
    given: dict[str, object] = {
        key: value for key, value in options.items() if value is not None
    }
    if len(given) > 1:
        raise typer.BadParameter("give only one version, branch, tag, or commit")
    return given


def _revision(selector: Selector, commit: str) -> str:
    label = describe(selector)
    return label if isinstance(selector, Commit) else f"{label} ({commit[:7]})"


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


def _sync_summary(result: SyncResult) -> str:
    written = len(result.written)
    removed = len(result.removed)
    parts = [f"wrote {written} {'file' if written == 1 else 'files'}"]
    if removed:
        parts.append(f"removed {removed} stale")
    return ", ".join(parts)


def _sync_after_edit(root: Path) -> None:
    """Sync from disk after a config edit, preserving the edit on failure."""
    try:
        sync_from_disk(root)
    except (ValueError, OSError) as error:
        typer.echo(
            f"Saved .catnip/config.toml, but cannot sync: {error}\n"
            "Fix the issue and run catnip sync",
            err=True,
        )
        raise typer.Exit(1) from error


@app.callback()
def main() -> None:
    """Share coding agent instructions, rules, and skills across projects."""


@app.command("version")
def show_version() -> None:
    """Print the installed CLI version."""
    typer.echo(installed_version("catnip"))


@app.command("init")
def init_project() -> None:
    """Initialize the current directory as a Catnip consumer."""
    with _reporting("initialize Catnip"):
        path = initialize(Path.cwd())
    typer.echo(f"Catnip project ready at {path}")


@app.command("validate")
def validate_command(
    path: Annotated[
        Path, typer.Argument(help="Directory of the suite to validate.")
    ] = Path("."),
) -> None:
    """Validate a suite directory without needing a consumer project."""
    errors = validate_suite(path)
    if errors:
        for error in errors:
            typer.echo(error, err=True)
        raise typer.Exit(1)
    typer.echo(f"Valid suite at {path}")


@app.command("sync")
def sync_project_command() -> None:
    """Resolve sources and generate agent files from .catnip/config.toml."""
    with _reporting("sync the project"):
        result = sync_from_disk(Path.cwd())
    typer.echo(f"Synced ({_sync_summary(result)})")


@app.command("status")
def status_command() -> None:
    """Show configured sources, selectors, and freshly resolved commits."""
    with _reporting("inspect project status"):
        project = load_project(Path.cwd())
        statuses = project_status(project)
    agents = ", ".join(agent.value for agent in Agent if agent in project.config.agents)
    typer.echo(f"Agents: {agents}")
    if not statuses:
        typer.echo("Sources: none")
        return
    for item in statuses:
        if item.commit is None:
            typer.echo(f"{item.alias}: local ({item.location})")
        else:
            version = (
                item.selector
                if item.selector == f"commit {item.commit[:7]}"
                else f"{item.selector} -> {item.commit[:7]}"
            )
            typer.echo(f"{item.alias}: {version}  {item.location}")


@app.command("diff")
def diff_command() -> None:
    """Preview file changes that catnip sync would apply."""
    with _reporting("diff the project"):
        project = load_project(Path.cwd())
        changes = diff_project(project)
    if not changes:
        typer.echo("Up to date")
        return
    typer.echo(format_diff(changes))


@app.command("check")
def check_command() -> None:
    """Verify generated files on disk match .catnip/config.toml."""
    with _reporting("check the project"):
        project = load_project(Path.cwd())
        changes = diff_project(project)
    if not changes:
        typer.echo("Up to date")
        return
    symbols = {"add": "+", "modify": "~", "delete": "-"}
    for change in changes:
        typer.echo(f"{symbols[change.kind]} {change.path}", err=True)
    typer.echo("Generated files are out of date. Run catnip sync", err=True)
    raise typer.Exit(1)


@app.command("clean")
def clean_command() -> None:
    """Remove Catnip-marked generated files while preserving user inputs."""
    with _reporting("clean the project"):
        project = load_project(Path.cwd())
        removed = clean_project(project.root)
    if not removed:
        typer.echo("Nothing to clean")
        return
    count = len(removed)
    typer.echo(f"Removed {count} generated {'item' if count == 1 else 'items'}")


@app.command("add")
def add_source(
    alias: Alias,
    source: Annotated[
        str,
        typer.Argument(
            metavar="SOURCE",
            help="URL or path of a Git repository, or a suite directory with --local.",
        ),
    ],
    local: Annotated[
        bool,
        typer.Option("--local", help="Add a live local suite directory without Git."),
    ] = False,
    path: Annotated[
        str | None, typer.Option(help="Directory of the suite in the repository.")
    ] = None,
    branch: BranchOption = None,
    tag: TagOption = None,
    commit: CommitOption = None,
) -> None:
    """Add a suite from a Git repository or a live local directory."""
    if local:
        if any(option is not None for option in (path, branch, tag, commit)):
            raise typer.BadParameter(
                "--local cannot be combined with --path, --branch, --tag, or --commit"
            )
        settings: dict[str, object] = {
            "local": source,
            "instructions": ["**"],
            "rules": ["**"],
            "skills": ["**"],
        }
        selector: dict[str, object] | None = None
    else:
        selector = _selector_settings(None, branch, tag, commit) or {
            "version": "latest"
        }
        settings = {
            "git": source,
            "path": path or ".",
            **selector,
            "instructions": ["**"],
            "rules": ["**"],
            "skills": ["**"],
        }
    with _reporting("add the source"):
        project = load_project(Path.cwd())
        if alias in project.config.sources:
            raise ConfigError(f"{alias}: this alias is already in use")
        candidate = parse_config({"sources": {alias: settings}})
        with snapshots(replace(project, config=candidate)) as (resolved,):
            try:
                load_suite(resolved.root)
            except SuiteError as error:
                raise SuiteError(f"{alias}: {error}") from error
        config.add_source(project.root, alias, settings)
    _sync_after_edit(project.root)
    if local or selector is None:
        typer.echo(f"Added {alias} from {source}")
    else:
        revision = _revision(parse_selector(selector), resolved.commit or "")
        typer.echo(f"Added {alias} at {revision}")


@app.command("remove")
def remove_source(alias: Alias) -> None:
    """Remove a source from the project."""
    with _reporting("remove the source"):
        project = load_project(Path.cwd())
        if alias not in project.config.sources:
            raise ConfigError(f"{alias}: no such source in .catnip/config.toml")
        config.remove_source(project.root, alias)
    _sync_after_edit(project.root)
    typer.echo(f"Removed {alias}")


@app.command("use")
def use_version(
    alias: Alias,
    version: Annotated[
        str | None,
        typer.Argument(metavar="[latest]", help="Follow the default branch."),
    ] = None,
    branch: BranchOption = None,
    tag: TagOption = None,
    commit: CommitOption = None,
) -> None:
    """Select which version of a source to use."""
    given = _selector_settings(version, branch, tag, commit)
    if not given:
        raise typer.BadParameter("give latest, --branch, --tag, or --commit")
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
    _sync_after_edit(project.root)
    typer.echo(f"{alias} now uses {_revision(selector, resolved.commit)}")


@app.command("pin")
def pin_source(alias: Alias) -> None:
    """Keep a source at its current commit. Undo with: catnip use ALIAS latest."""
    with _reporting("pin the source"):
        project = load_project(Path.cwd())
        source, url = _git_source(project, alias)
        try:
            commit = resolve(url, source.selector).commit
        except GitError as error:
            raise GitError(f"{alias}: {error}") from error
        if not isinstance(source.selector, Commit):
            config.select_version(project.root, alias, "commit", commit)
    _sync_after_edit(project.root)
    typer.echo(f"{alias} is pinned to {commit}")
