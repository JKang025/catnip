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


def _walk_collecting(root: Path, path: Path, errors: list[str]) -> list[Path]:
    """Return regular files in stable order, recording any symlinks into errors."""
    if path.is_symlink():
        errors.append(f"{path.relative_to(root).as_posix()}: symlinks not allowed")
        return []
    if path.is_dir():
        files: list[Path] = []
        for entry in sorted(path.iterdir()):
            files.extend(_walk_collecting(root, entry, errors))
        return files
    return [] if path.name == ".DS_Store" else [path]


def _validate_markdown(
    root: Path,
    section: str,
    parse: Callable[[str, str, object], object],
    errors: list[str],
) -> None:
    directory = root / section
    for file in _walk_collecting(root, directory, errors):
        rel = file.relative_to(root).as_posix()
        if file.suffix != ".md":
            errors.append(f"{rel}: expected only .md files under {section}/")
            continue
        try:
            frontmatter, body = _read(file)
            parse(file.relative_to(directory).as_posix(), body, frontmatter)
        except ValueError as error:
            errors.append(f"{rel}: {error}")


def _validate_skills(root: Path, errors: list[str]) -> None:
    directory = root / "skills"
    files = _walk_collecting(root, directory, errors)
    folders = {file.parent: file for file in files if file.name == "SKILL.md"}
    names: dict[str, str] = {}
    for folder, file in folders.items():
        rel = file.relative_to(root).as_posix()
        if folder == directory:
            errors.append(f"{rel}: expected each skill in a folder under skills/")
            continue
        nested = next((parent for parent in folder.parents if parent in folders), None)
        if nested is not None:
            outer = nested.relative_to(root).as_posix()
            errors.append(f"{rel}: nested inside the skill at {outer}/")
            continue
        try:
            frontmatter, body = _read(file)
            resources = tuple(
                other.relative_to(folder).as_posix()
                for other in files
                if other != file and other.is_relative_to(folder)
            )
            skill = parse_skill(
                folder.relative_to(directory).as_posix(), body, frontmatter, resources
            )
        except ValueError as error:
            errors.append(f"{rel}: {error}")
            continue
        if skill.name in names:
            errors.append(
                f"{rel}: name: {skill.name!r} is already used by {names[skill.name]}"
            )
        else:
            names[skill.name] = rel


def validate_suite(root: Path) -> list[str]:
    """Return every problem found in a suite directory, or an empty list if valid."""
    if not root.is_dir():
        return [f"{root}: expected a directory"]
    errors: list[str] = []
    present: set[str] = set()
    for name in SECTIONS:
        path = root / name
        if path.is_dir() or path.is_symlink():
            present.add(name)
        elif path.exists():
            errors.append(f"{name}: expected a directory")
    if not present:
        if not errors:
            errors.append("suite: expected an instructions/, rules/, or skills/ folder")
        return errors
    if "instructions" in present:
        _validate_markdown(root, "instructions", parse_instruction, errors)
    if "rules" in present:
        _validate_markdown(root, "rules", parse_rule, errors)
    if "skills" in present:
        _validate_skills(root, errors)
    return errors
