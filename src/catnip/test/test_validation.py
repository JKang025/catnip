from pathlib import Path

import pytest

from catnip.config import load_project
from catnip.models import Agent, Branch, Commit, GitSource, LocalSource, Selector, Tag
from catnip.validation import parse_config, parse_instruction, parse_skill


def test_example_selects_two_suites_from_one_repo() -> None:
    root = Path(__file__).resolve().parents[3]
    config = load_project(root / "examples/consumer").config
    assert list(config.sources) == ["personal", "work"]
    personal, work = config.sources.values()
    assert isinstance(personal, GitSource) and isinstance(work, GitSource)
    assert personal.git == work.git
    assert personal.path != work.path
    assert personal.selector == work.selector == "latest"
    assert personal.instructions == ("general/**",)
    assert personal.rules == ("languages/python.md",)


@pytest.mark.parametrize(
    ("data", "selector"),
    [
        ({}, "latest"),
        ({"version": "latest"}, "latest"),
        ({"branch": "feature/x"}, Branch("feature/x")),
        ({"tag": "v0.1.0"}, Tag("v0.1.0")),
        ({"commit": "AB" * 20}, Commit("ab" * 20)),
    ],
)
def test_selectors(data: dict[str, object], selector: Selector) -> None:
    config = parse_config({"sources": {"work": {"git": "repo", **data}}})
    assert config.sources["work"] == GitSource(git="repo", selector=selector)


@pytest.mark.parametrize("commit", ["9f2c1ab", "g" * 40, "a" * 41, 1])
def test_commit_requires_full_hash(commit: object) -> None:
    with pytest.raises(ValueError, match=r"sources.work: commit: expected"):
        parse_config({"sources": {"work": {"git": "repo", "commit": commit}}})


def test_rejects_two_selectors() -> None:
    source = {"git": "repo", "branch": "dev", "version": "latest"}
    with pytest.raises(ValueError, match="sources.work: version, branch: set only one"):
        parse_config({"sources": {"work": source}})


@pytest.mark.parametrize("selector", [1, True, 2.5, "1", "v1", "head", "main"])
def test_invalid_selector(selector: object) -> None:
    with pytest.raises(ValueError, match=r"sources.work: version"):
        parse_config({"sources": {"work": {"git": "repo", "version": selector}}})


@pytest.mark.parametrize("alias", ["", "my suite", "../root", "-x", "local", "Local"])
def test_invalid_alias(alias: str) -> None:
    with pytest.raises(ValueError, match="alias"):
        parse_config({"sources": {alias: {"git": "repo"}}})


@pytest.mark.parametrize(
    "value", [{"agent": []}, {"sources": []}, {"agents": "all"}, {"agents": []}]
)
def test_invalid_config(value: object) -> None:
    with pytest.raises(ValueError):
        parse_config(value)


@pytest.mark.parametrize(
    "source",
    [
        {},
        {"git": " "},
        {"git": False},
        {"git": "repo", "typo": 1},
        {"local": "../dev", "version": "latest"},
        {"local": "dev", "branch": "main"},
        {"local": "dev", "git": "repo"},
        {"git": "repo", "branch": ""},
        {"git": "repo", "tag": 1},
        {"git": "repo", "skills": "*"},
        {"git": "repo", "instructions": ["../*"]},
        {"git": "repo", "rules": "**"},
        {"git": "repo", "exclude_rules": "**"},
        {"git": "repo", "exclude": ["**"]},
    ],
)
def test_invalid_source(source: object) -> None:
    with pytest.raises(ValueError, match="sources.work"):
        parse_config({"sources": {"work": source}})


@pytest.mark.parametrize("path", ["/outside", "nested/../outside", r"..\outside"])
def test_git_paths_stay_in_repo(path: str) -> None:
    with pytest.raises(ValueError, match="relative path"):
        parse_config({"sources": {"work": {"git": "repo", "path": path}}})


@pytest.mark.parametrize("location", [{"git": "repo"}, {"local": "dev"}])
def test_patterns(location: dict[str, object]) -> None:
    data = {**location, "rules": ["a/*"], "exclude_skills": ["b", "c"]}
    source = parse_config({"sources": {"work": data}}).sources["work"]
    assert (source.instructions, source.rules) == (("**",), ("a/*",))
    assert (source.skills, source.exclude_skills) == (("**",), ("b", "c"))


def test_local_source_accepts_sibling_directory() -> None:
    config = parse_config({"sources": {"dev": {"local": "../dev"}}})
    assert config.sources["dev"] == LocalSource(local=Path("../dev"))


@pytest.mark.parametrize("agents", [[], ["unknown"], "codex"])
def test_invalid_targets(agents: object) -> None:
    with pytest.raises(ValueError):
        parse_skill(
            "review",
            "",
            {"name": "review", "description": "Review code", "agents": agents},
        )


def test_frontmatter_preserves_skill_metadata_and_filters_targets() -> None:
    data = {
        "name": "review",
        "description": "Review code",
        "agents": ["claude"],
        "license": "MIT",
    }
    skill = parse_skill("review", "Review", data)
    assert skill.agents == frozenset({Agent.CLAUDE})
    assert skill.metadata == {"license": "MIT"}
    assert parse_instruction("comments.md", "", {}).agents == "all"
    assert parse_instruction(
        "comments.md", "", {"agents": ["codex"]}
    ).agents == frozenset({Agent.CODEX})


def test_invalid_frontmatter() -> None:
    with pytest.raises(ValueError, match="description"):
        parse_skill("review", "", {"name": "review"})
    with pytest.raises(ValueError, match="unknown field"):
        parse_instruction("comments.md", "", {"agent": "codex"})
    with pytest.raises(ValueError, match="relative path"):
        parse_skill(
            "review", "", {"name": "review", "description": "Review"}, ("../other",)
        )


@pytest.mark.parametrize("name", ["a", "code-review", "0-9", "a" * 64])
def test_skill_names(name: str) -> None:
    data = {"name": name, "description": "Review"}
    assert parse_skill("folder", "", data).name == name


@pytest.mark.parametrize(
    "name", ["Review", "-a", "a-", "a--b", "a_b", "a/b", "é", "a\n", "a" * 65, 1, None]
)
def test_invalid_skill_names(name: object) -> None:
    with pytest.raises(ValueError, match="^name: "):
        parse_skill("folder", "", {"name": name, "description": "Review"})
