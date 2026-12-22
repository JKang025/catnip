"""Read a suite directory into frozen records."""

import re
from collections.abc import Callable, Generator, Iterator
from contextlib import contextmanager
from pathlib import Path

import yaml

from catnip.models import SECTIONS, Skill, Suite
from catnip.validation import parse_instruction, parse_rule, parse_skill

FRONTMATTER = re.compile(
    r"\A---[ \t]*\n(?P<yaml>.*?)^---[ \t]*(?:\n|\Z)", re.DOTALL | re.MULTILINE
)


class SuiteError(ValueError):
    """A problem in a suite, naming the file relative to the suite root."""


@contextmanager
def _naming(root: Path, path: Path) -> Generator[None, None, None]:
    try:
        yield
    except ValueError as error:
        raise SuiteError(f"{path.relative_to(root).as_posix()}: {error}") from error


def _walk(root: Path, path: Path) -> Iterator[Path]:
    """Yield files in a stable order, refusing to read through symlinks."""
    if path.is_symlink():
        raise SuiteError(f"{path.relative_to(root).as_posix()}: symlinks not allowed")
    if path.is_dir():
        for entry in sorted(path.iterdir()):
            yield from _walk(root, entry)
    elif path.name != ".DS_Store":  # macOS adds these to folders it displays.
        yield path


def _read(path: Path) -> tuple[object, str]:
    """Split a Markdown file into decoded frontmatter and its body."""
    # A byte order mark would otherwise hide the opening delimiter.
    text = path.read_text(encoding="utf-8-sig")
    match = FRONTMATTER.match(text)
    if match is None:
        if text.partition("\n")[0].rstrip() == "---":
            raise ValueError("frontmatter: missing closing ---")
        return dict[str, object](), text
    try:
        data: object = yaml.safe_load(match["yaml"])
    except yaml.YAMLError as error:
        raise ValueError(f"frontmatter: {error}") from error
    body = text[match.end() :]
    return dict[str, object]() if data is None else data, body


def _markdown[T](
    root: Path, section: str, parse: Callable[[str, str, object], T]
) -> Iterator[T]:
    """Parse every file of a section that holds one item per Markdown file."""
    directory = root / section
    for file in _walk(root, directory):
        with _naming(root, file):
            if file.suffix != ".md":
                raise ValueError(f"expected only .md files under {section}/")
            frontmatter, body = _read(file)
            path = file.relative_to(directory).as_posix()
            yield parse(path, body, frontmatter)


def _skills(root: Path) -> Iterator[Skill]:
    directory = root / "skills"
    files = list(_walk(root, directory))
    folders = {file.parent: file for file in files if file.name == "SKILL.md"}
    names: dict[str, str] = {}
    for folder, file in folders.items():
        with _naming(root, file):
            if folder == directory:
                raise ValueError("expected each skill in a folder under skills/")
            for parent in folder.parents:
                if parent in folders:
                    outer = parent.relative_to(root).as_posix()
                    raise ValueError(f"nested inside the skill at {outer}/")
            frontmatter, body = _read(file)
            resources = tuple(
                other.relative_to(folder).as_posix()
                for other in files
                if other != file and other.is_relative_to(folder)
            )
            path = folder.relative_to(directory).as_posix()
            skill = parse_skill(path, body, frontmatter, resources)
            if skill.name in names:
                raise ValueError(
                    f"name: {skill.name!r} is already used by {names[skill.name]}"
                )
            names[skill.name] = file.relative_to(root).as_posix()
            yield skill


def load_suite(root: Path) -> Suite:
    """Parse a whole suite, or fail naming the offending file."""
    present = set[str]()
    for name in SECTIONS:
        path = root / name
        if path.is_dir() or path.is_symlink():
            present.add(name)
        elif path.exists():
            raise SuiteError(f"{name}: expected a directory")
    if not present:
        raise SuiteError("suite: expected an instructions/, rules/, or skills/ folder")
    return Suite(
        instructions=tuple(_markdown(root, "instructions", parse_instruction))
        if "instructions" in present
        else (),
        rules=tuple(_markdown(root, "rules", parse_rule)) if "rules" in present else (),
        skills=tuple(_skills(root)) if "skills" in present else (),
    )
