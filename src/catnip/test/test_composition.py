import shutil
from pathlib import Path

import pytest

from catnip.composition import CompositionError, compose, load_sources
from catnip.config import load_project
from catnip.models import (
    Agent,
    Agents,
    Composition,
    Instruction,
    LocalSource,
    Project,
    ProjectConfig,
    ResolvedSource,
    Rule,
    SelectedSuite,
    Skill,
    Suite,
    Targets,
)
from catnip.selection import SelectionError
from catnip.suite import SuiteError

EXAMPLES = Path(__file__).resolve().parents[3] / "examples"
ALL = frozenset(Agent)


def skill(name: str, path: str | None = None, agents: Targets = "all") -> Skill:
    return Skill(
        path=path or name, name=name, description="Help", body="", agents=agents
    )


def selected(alias: str, suite: Suite) -> SelectedSuite:
    return SelectedSuite(alias=alias, root=Path(alias), suite=suite)


def test_example_project_for_each_agent() -> None:
    project = load_project(EXAMPLES / "consumer")
    resolved = [
        ResolvedSource(alias=alias, root=EXAMPLES / alias)
        for alias in project.config.sources
    ]
    result = compose(project.config.agents, load_sources(project, resolved))
    assert list(result) == [Agent.CODEX, Agent.CLAUDE, Agent.GEMINI]
    for agent, composition in result.items():
        instructions = [
            (found.alias, found.item.path) for found in composition.instructions
        ]
        expected = [
            ("personal", "general/comments.md"),
            ("work", "conventions.md"),
            ("local", "project.md"),
        ]
        # project.md targets only Codex and Claude.
        assert instructions == (expected[:2] if agent is Agent.GEMINI else expected)
        assert [(found.alias, found.item.path) for found in composition.rules] == [
            ("personal", "languages/python.md")
        ]
        assert [(found.alias, found.item.name) for found in composition.skills] == [
            ("personal", "code-review"),
            ("work", "write-tests"),
            ("local", "check-example"),
        ]


def test_keeps_source_order_and_equal_paths() -> None:
    suite = Suite(
        instructions=(Instruction(path="a.md", body=""),),
        rules=(Rule(path="a.md", body="", paths=("*",)),),
    )
    result = compose(ALL, [selected("z", suite), selected("a", suite)])
    for composition in result.values():
        assert [found.alias for found in composition.instructions] == ["z", "a"]
        assert [found.alias for found in composition.rules] == ["z", "a"]


def test_filters_every_kind_by_agent() -> None:
    agents: Agents = frozenset({Agent.CLAUDE})
    suite = Suite(
        instructions=(Instruction(path="a.md", body="", agents=agents),),
        rules=(Rule(path="a.md", body="", paths=("*",), agents=agents),),
        skills=(skill("a", agents=agents),),
    )
    result = compose(ALL, [selected("work", suite)])
    claude = result[Agent.CLAUDE]
    assert claude.instructions and claude.rules and claude.skills
    assert result[Agent.CODEX] == result[Agent.GEMINI] == Composition()


def test_skips_agents_that_the_project_does_not_enable() -> None:
    suites = [selected("work", Suite(skills=(skill("a"),)))]
    assert list(compose(frozenset({Agent.GEMINI}), suites)) == [Agent.GEMINI]


def test_skill_name_clash_names_both_files() -> None:
    suites = [
        selected("personal", Suite(skills=(skill("lint", "python/lint"),))),
        selected("local", Suite(skills=(skill("lint"),))),
    ]
    with pytest.raises(CompositionError) as caught:
        compose(frozenset({Agent.CLAUDE, Agent.CODEX}), suites)
    assert str(caught.value) == (
        "more than one skill is named 'lint' for codex, claude\n"
        "  personal: skills/python/lint/SKILL.md\n"
        "  local: skills/lint/SKILL.md\n"
        "Leave one out with exclude_skills, or rename one"
    )


def test_skill_name_can_repeat_for_different_agents() -> None:
    suites = [
        selected("a", Suite(skills=(skill("lint", agents=frozenset({Agent.CODEX})),))),
        selected("b", Suite(skills=(skill("lint", agents=frozenset({Agent.CLAUDE})),))),
    ]
    result = compose(ALL, suites)
    assert [found.alias for found in result[Agent.CODEX].skills] == ["a"]
    assert [found.alias for found in result[Agent.CLAUDE].skills] == ["b"]
    with pytest.raises(CompositionError, match="for codex\n"):
        compose(ALL, [*suites, selected("c", Suite(skills=(skill("lint"),)))])


def local_project(tmp_path: Path, **patterns: tuple[str, ...]) -> Project:
    source = LocalSource(local=Path("dev"), **patterns)
    return Project(root=tmp_path, config=ProjectConfig(sources={"dev": source}))


def test_excluding_a_skill_settles_a_clash(tmp_path: Path) -> None:
    for root in (tmp_path / "dev", tmp_path / ".catnip"):
        shutil.copytree(EXAMPLES / "work", root)
    resolved = [ResolvedSource(alias="dev", root=tmp_path / "dev")]
    project = local_project(tmp_path)
    with pytest.raises(CompositionError, match="'write-tests'"):
        compose(ALL, load_sources(project, resolved))
    project = local_project(tmp_path, exclude_skills=("write-tests",))
    result = compose(ALL, load_sources(project, resolved))
    assert [found.alias for found in result[Agent.CODEX].skills] == ["local"]


def test_project_without_local_content(tmp_path: Path) -> None:
    (tmp_path / ".catnip").mkdir()
    assert load_sources(Project(root=tmp_path, config=ProjectConfig()), []) == []


def test_errors_name_the_source(tmp_path: Path) -> None:
    shutil.copytree(EXAMPLES / "work", tmp_path / "dev")
    resolved = [ResolvedSource(alias="dev", root=tmp_path / "dev")]
    with pytest.raises(SelectionError, match="^dev: rules: gone.md not found"):
        load_sources(local_project(tmp_path, rules=("gone.md",)), resolved)
    (tmp_path / "dev/rules").mkdir()
    (tmp_path / "dev/rules/a.md").write_text("Body")
    with pytest.raises(SuiteError, match="^dev: rules/a.md: paths: "):
        load_sources(local_project(tmp_path), resolved)
    (tmp_path / ".catnip/skills").mkdir(parents=True)
    (tmp_path / ".catnip/skills/SKILL.md").write_text("Body")
    with pytest.raises(SuiteError, match="^local: skills/SKILL.md: "):
        load_sources(Project(root=tmp_path, config=ProjectConfig()), [])
