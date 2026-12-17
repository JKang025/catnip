from pathlib import Path

import pytest

from catnip.models import Instruction, Rule, Selection, Skill, Suite
from catnip.selection import SelectionError, matches, select
from catnip.suite import load_suite

EXAMPLES = Path(__file__).resolve().parents[3] / "examples"

SUITE = Suite(
    instructions=(
        Instruction(path="general/comments.md", body=""),
        Instruction(path="style.md", body=""),
    ),
    rules=(
        Rule(path="languages/python.md", body="", paths=("**/*.py",)),
        Rule(path="languages/rust.md", body="", paths=("**/*.rs",)),
    ),
    skills=(
        Skill(path="python/lint", name="lint-python", description="Lint", body=""),
        Skill(path="review", name="review", description="Review", body=""),
    ),
)


@pytest.mark.parametrize(
    ("path", "pattern", "expected"),
    [
        ("a.md", "**", True),
        ("a/b/c.md", "**", True),
        ("a.md", "*", True),
        ("a/b.md", "*", False),
        ("a/b.md", "a/*", True),
        ("a/b/c.md", "a/*", False),
        ("a/b/c.md", "a/**", True),
        ("ab/c.md", "a/**", False),
        ("c.md", "**/c.md", True),
        ("a/b/c.md", "**/c.md", True),
        ("a/c.md", "a/**/c.md", True),
        ("a/b/b/c.md", "a/**/c.md", True),
        ("a/b/c.md", "**/b/**", True),
        ("a.md", "?.md", True),
        ("a.md", "[ab].md", True),
        ("A.md", "a.md", False),
        ("a.md", "./a.md", True),
        ("a/b.md", "a", False),
        ("a/b.md", "a?b.md", False),
    ],
)
def test_matches(path: str, pattern: str, expected: bool) -> None:
    assert matches(path, pattern) is expected


def test_defaults_select_everything() -> None:
    assert select(SUITE, Selection()) == SUITE


def test_overlapping_patterns_keep_suite_order_without_repeats() -> None:
    selection = Selection(
        instructions=("style.md", "**", "general/*"),
        rules=("languages/rust.md", "languages/*"),
        skills=("review", "**"),
    )
    assert select(SUITE, selection) == SUITE


def test_excludes_win_over_includes() -> None:
    selection = Selection(
        instructions=("style.md", "general/*"),
        exclude_instructions=("general/**",),
        exclude_rules=("languages/rust.md",),
        exclude_skills=("review",),
    )
    selected = select(SUITE, selection)
    assert [item.path for item in selected.instructions] == ["style.md"]
    assert [item.path for item in selected.rules] == ["languages/python.md"]
    assert [item.path for item in selected.skills] == ["python/lint"]


def test_empty_lists_and_unmatched_wildcards_select_nothing() -> None:
    selection = Selection(
        instructions=(),
        rules=("frameworks/**",),
        skills=("go/*",),
        exclude_skills=("x*",),
    )
    assert select(SUITE, selection) == Suite()


@pytest.mark.parametrize(
    ("selection", "message"),
    [
        (Selection(instructions=("general",)), "instructions: general not found"),
        (Selection(rules=("**", "languages/pyhton.md")), "rules: languages/pyhton.md"),
        (Selection(skills=("lint-python",)), "skills: lint-python not found"),
        (Selection(exclude_skills=("gone",)), "exclude_skills: gone not found"),
    ],
)
def test_exact_path_must_exist(selection: Selection, message: str) -> None:
    with pytest.raises(SelectionError, match=f"^{message}"):
        select(SUITE, selection)


def test_example_leaves_out_the_rust_rule() -> None:
    suite = load_suite(EXAMPLES / "personal")
    selected = select(suite, Selection(rules=("languages/python.md",)))
    assert [item.path for item in selected.rules] == ["languages/python.md"]
    assert (selected.instructions, selected.skills) == (
        suite.instructions,
        suite.skills,
    )
