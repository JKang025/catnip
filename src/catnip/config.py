"""Read and edit project configuration while preserving TOML comments."""

from collections.abc import Generator, Mapping
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile

import tomlkit
from tomlkit.exceptions import ParseError
from tomlkit.items import AbstractTable, InlineTable, Table
from tomlkit.toml_document import TOMLDocument

from catnip.models import Agent, Project, ProjectConfig
from catnip.validation import SELECTOR_KEYS, parse_config


class ConfigError(ValueError):
    """A configuration problem with a path suitable for CLI diagnostics."""


def _document(path: Path) -> TOMLDocument:
    try:
        return tomlkit.parse(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise ConfigError(f"{path} not found. Run catnip init first") from error
    except (ParseError, UnicodeError) as error:
        raise ConfigError(f"{path}: {error}") from error


def _validate(path: Path, document: TOMLDocument) -> ProjectConfig:
    try:
        return parse_config(document.unwrap())
    except ValueError as error:
        raise ConfigError(f"{path}: {error}") from error


def load_project(root: Path) -> Project:
    path = root / ".catnip/config.toml"
    return Project(root=root, config=_validate(path, _document(path)))


def initialize(root: Path) -> Path:
    """Create missing project inputs without replacing existing files."""
    directory = root / ".catnip"
    path = directory / "config.toml"
    for entry in (directory, path, directory / "instructions", directory / "skills"):
        if entry.is_symlink():
            raise ConfigError(f"Refusing to initialize through symlink {entry}")
    directory.mkdir(exist_ok=True)
    if path.exists():
        load_project(root)
    for name in ("instructions", "skills"):
        (directory / name).mkdir(exist_ok=True)
    if not path.exists():
        with path.open("x", encoding="utf-8") as stream:
            stream.write(tomlkit.dumps({"agents": [agent.value for agent in Agent]}))
    return path


@contextmanager
def edit_config(root: Path) -> Generator[TOMLDocument, None, None]:
    """Commit a valid edit atomically. Failed edits leave the original intact."""
    path = root / ".catnip/config.toml"
    if path.is_symlink() or path.parent.is_symlink():
        raise ConfigError(f"Refusing to edit through symlink {path}")
    document = _document(path)
    yield document
    text = document.as_string()
    try:
        # Check the text that will be saved, not only the edited values.
        _validate(path, tomlkit.parse(text))
    except ParseError as error:
        raise ConfigError(f"{path}: {error}") from error
    with NamedTemporaryFile(dir=path.parent, delete_on_close=False) as stream:
        stream.write(text.encode())
        stream.close()
        Path(stream.name).replace(path)


def _sources(document: TOMLDocument) -> AbstractTable:
    sources = document["sources"]
    if not isinstance(sources, AbstractTable):
        # tomlkit splits dotted keys such as sources.work.git into fragments.
        raise ConfigError("sources: rewrite dotted keys as [sources.<alias>] tables")
    return sources


def add_source(root: Path, alias: str, settings: Mapping[str, object]) -> None:
    """Append a source, which makes it last in composition order."""
    with edit_config(root) as document:
        if "sources" not in document:
            # A super table has no [sources] header of its own.
            document["sources"] = tomlkit.table(is_super_table=True)
        sources = _sources(document)
        if isinstance(sources, InlineTable):
            raise ConfigError("sources: rewrite the inline table as [sources.<alias>]")
        table = tomlkit.table()
        table.update(settings)
        sources[alias] = table


def _following_text(table: Table) -> str:
    """Return text after a table's last setting that belongs to what comes next.

    tomlkit stores the comment above a header at the end of the previous table.
    Text before the first blank line is about the table itself. Without a blank
    line the owner is unclear, so return everything rather than lose a comment.
    """
    text = ""
    for key, item in reversed(table.value.body):
        if key is not None:
            break
        text = item.as_string() + text
    _, blank, following = f"\n{text}".partition("\n\n")
    return following if blank else text


def remove_source(root: Path, alias: str) -> None:
    """Delete a source, keeping the comments that introduce the next one."""
    with edit_config(root) as document:
        sources = _sources(document)
        removed = sources[alias]
        aliases = list(sources)
        following = _following_text(removed) if isinstance(removed, Table) else ""
        del sources[alias]
        if not sources:
            del document["sources"]
        if aliases[-1] != alias:
            successor = sources[aliases[aliases.index(alias) + 1]]
            if isinstance(successor, Table):
                successor.trivia.indent = following + successor.trivia.indent
        else:
            for line in following.splitlines():
                document.add(tomlkit.comment(line.removeprefix("#").strip()))


def select_version(root: Path, alias: str, key: str, value: object) -> None:
    """Replace a Git source's selector in place, keeping its inline comment."""
    with edit_config(root) as document:
        source = _sources(document)[alias]
        if not isinstance(source, AbstractTable):
            raise ConfigError(f"sources.{alias}: expected a table")
        current = next((name for name in SELECTOR_KEYS if name in source), None)
        if current is not None:
            # Deleting and adding keys would lose the comment and the position.
            source.value._replace(current, key, tomlkit.item(value))
            return
        # Add the key before any comment that introduces the next source.
        body = source.value.body
        end = len(body)
        while end and body[end - 1][0] is None:
            end -= 1
        trailing = body[end:]
        del body[end:]
        source[key] = value
        body.extend(trailing)
