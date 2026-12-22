"""Choose the parts of a suite that a source asks for."""

from collections.abc import Sequence
from fnmatch import fnmatchcase
from pathlib import PurePosixPath

from catnip.models import Instruction, Rule, Selection, Skill, Suite


class SelectionError(ValueError):
    """A pattern that names something the suite does not contain."""


def _match_parts(path: Sequence[str], pattern: Sequence[str]) -> bool:
    if not pattern:
        return not path
    if pattern[0] == "**":
        # Let ** stand for no segments, then one, and so on.
        return any(_match_parts(path[i:], pattern[1:]) for i in range(len(path) + 1))
    return (
        bool(path)
        and fnmatchcase(path[0], pattern[0])
        and _match_parts(path[1:], pattern[1:])
    )


def matches(path: str, pattern: str) -> bool:
    """Match a whole path. Only ** crosses folders."""
    return _match_parts(PurePosixPath(path).parts, PurePosixPath(pattern).parts)


def _check_exact(
    section: str, paths: Sequence[str], include: Sequence[str], exclude: Sequence[str]
) -> None:
    for setting, patterns in ((section, include), (f"exclude_{section}", exclude)):
        for pattern in patterns:
            wildcard = any(character in pattern for character in "*?[")
            if not wildcard and not any(matches(path, pattern) for path in paths):
                raise SelectionError(f"{setting}: {pattern} not found in the suite")


def _included(path: str, include: Sequence[str], exclude: Sequence[str]) -> bool:
    return any(matches(path, pattern) for pattern in include) and not any(
        matches(path, pattern) for pattern in exclude
    )


def _instructions(
    items: tuple[Instruction, ...], selection: Selection
) -> tuple[Instruction, ...]:
    _check_exact(
        "instructions",
        [item.path for item in items],
        selection.instructions,
        selection.exclude_instructions,
    )
    # Filtering the items keeps their order and never repeats one.
    return tuple(
        item
        for item in items
        if _included(item.path, selection.instructions, selection.exclude_instructions)
    )


def _rules(items: tuple[Rule, ...], selection: Selection) -> tuple[Rule, ...]:
    _check_exact(
        "rules",
        [item.path for item in items],
        selection.rules,
        selection.exclude_rules,
    )
    return tuple(
        item
        for item in items
        if _included(item.path, selection.rules, selection.exclude_rules)
    )


def _skills(items: tuple[Skill, ...], selection: Selection) -> tuple[Skill, ...]:
    _check_exact(
        "skills",
        [item.path for item in items],
        selection.skills,
        selection.exclude_skills,
    )
    return tuple(
        item
        for item in items
        if _included(item.path, selection.skills, selection.exclude_skills)
    )


def select(suite: Suite, selection: Selection) -> Suite:
    """Keep items that match an include pattern and no exclude pattern."""
    return Suite(
        instructions=_instructions(suite.instructions, selection),
        rules=_rules(suite.rules, selection),
        skills=_skills(suite.skills, selection),
    )
