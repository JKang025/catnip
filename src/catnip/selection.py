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


def _select[T: (Instruction, Rule, Skill)](
    section: str, items: tuple[T, ...], include: Sequence[str], exclude: Sequence[str]
) -> tuple[T, ...]:
    for setting, patterns in ((section, include), (f"exclude_{section}", exclude)):
        for pattern in patterns:
            wildcard = any(character in pattern for character in "*?[")
            if not wildcard and not any(matches(item.path, pattern) for item in items):
                raise SelectionError(f"{setting}: {pattern} not found in the suite")
    # Filtering the items keeps their order and never repeats one.
    return tuple(
        item
        for item in items
        if any(matches(item.path, pattern) for pattern in include)
        and not any(matches(item.path, pattern) for pattern in exclude)
    )


def select(suite: Suite, selection: Selection) -> Suite:
    """Keep items that match an include pattern and no exclude pattern."""
    return Suite(
        instructions=_select(
            "instructions",
            suite.instructions,
            selection.instructions,
            selection.exclude_instructions,
        ),
        rules=_select("rules", suite.rules, selection.rules, selection.exclude_rules),
        skills=_select(
            "skills", suite.skills, selection.skills, selection.exclude_skills
        ),
    )
