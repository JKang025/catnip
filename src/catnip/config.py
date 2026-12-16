"""Read and edit project configuration while preserving TOML comments."""

from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile

import tomlkit
from pydantic import ValidationError
from tomlkit.exceptions import ParseError
from tomlkit.toml_document import TOMLDocument

from catnip.models import Agent, Project, ProjectConfig


class ConfigError(ValueError):
    """A configuration problem with a path suitable for CLI diagnostics."""


def _document(path: Path) -> TOMLDocument:
    try:
        return tomlkit.parse(path.read_text(encoding="utf-8"))
    except (ParseError, UnicodeError) as error:
        raise ConfigError(f"{path}: {error}") from error


def _validate(path: Path, document: TOMLDocument) -> ProjectConfig:
    try:
        return ProjectConfig.model_validate(document.unwrap())
    except ValidationError as error:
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
    _validate(path, document)
    with NamedTemporaryFile(dir=path.parent, delete_on_close=False) as stream:
        stream.write(document.as_string().encode())
        stream.close()
        Path(stream.name).replace(path)
