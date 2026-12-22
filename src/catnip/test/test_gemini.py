from pathlib import Path

import pytest

from catnip.agents import (
    MARKER,
    CompatibilityError,
    check_compatibility,
    gemini_layout,
    plan_compositions,
)
from catnip.composition import compose, load_sources
from catnip.config import load_project
from catnip.models import Agent, Composition, Skill, SourcedSkill
from catnip.snapshots import snapshots
from catnip.test.repository import Repository


def _skill(tmp_path: Path, alias: str, path: str, name: str = "review") -> SourcedSkill:
    return SourcedSkill(
        alias=alias,
        root=tmp_path,
        item=Skill(path=path, name=name, description="Review code.", body="Check."),
    )


def test_renders_example_project_for_all_agents_and_shares_rules(
    repository: Repository,
) -> None:
    root = repository.root / "examples/consumer"
    config = root / ".catnip/config.toml"
    url = "https://github.com/JKang025/catnip.git"
    config.write_text(config.read_text().replace(url, repository.url))
    project = load_project(root)

    with snapshots(project) as resolved:
        suites = load_sources(project, resolved)
        compositions = compose(project.config.agents, suites)
        artifacts = plan_compositions(compositions)

    files = {artifact.destination: artifact for artifact in artifacts}
    assert sorted(files) == [
        ".agents/skills/check-example/SKILL.md",
        ".agents/skills/code-review/SKILL.md",
        ".agents/skills/write-tests/SKILL.md",
        ".catnip/generated/rules/personal/languages/python.md",
        ".claude/rules/personal/languages/python.md",
        ".claude/skills/check-example/SKILL.md",
        ".claude/skills/code-review/SKILL.md",
        ".claude/skills/write-tests/SKILL.md",
        ".gemini/skills/check-example/SKILL.md",
        ".gemini/skills/code-review/SKILL.md",
        ".gemini/skills/write-tests/SKILL.md",
        "AGENTS.md",
        "CLAUDE.md",
        "GEMINI.md",
    ]

    # Local project.md targets [codex, claude] only, so GEMINI.md omits it.
    assert (
        files["GEMINI.md"].content.decode()
        == f"""\
{MARKER}

Explain constraints that a reader cannot infer from the code.

Include a summary and a reproducible test plan in each pull request.

## Rules

- Before working on files matching `**/*.py`, read `.catnip/generated/rules/personal/languages/python.md`.
"""
    )
    assert files["GEMINI.md"].origins == (
        "personal: instructions/general/comments.md",
        "work: instructions/conventions.md",
        "personal: rules/languages/python.md",
    )

    assert (
        files[".gemini/skills/code-review/SKILL.md"].content.decode()
        == f"""\
---
name: code-review
description: Review a change for regressions and missing tests.
---
{MARKER}

Read the changed behavior and its callers. For each regression, give the
smallest reproducing input and the expected result. Cite the affected line.
"""
    )


def test_gemini_omits_empty_gemini_md() -> None:
    assert gemini_layout(Composition()) == []


def test_rejects_codex_only_skill_when_gemini_is_enabled(tmp_path: Path) -> None:
    codex_only = _skill(tmp_path, "personal", "codex-review", name="review")
    compositions = {
        Agent.CODEX: Composition(skills=(codex_only,)),
        Agent.GEMINI: Composition(),
    }
    with pytest.raises(CompatibilityError) as caught:
        plan_compositions(compositions)
    message = str(caught.value)
    assert "skill 'review'" in message
    assert "personal: skills/codex-review/SKILL.md" in message
    assert ".agents/skills/" in message


def test_rejects_same_skill_name_from_different_sources_for_codex_and_gemini(
    tmp_path: Path,
) -> None:
    codex_skill = _skill(tmp_path, "personal", "codex/review", name="review")
    gemini_skill = _skill(tmp_path, "work", "gemini/review", name="review")
    compositions = {
        Agent.CODEX: Composition(skills=(codex_skill,)),
        Agent.GEMINI: Composition(skills=(gemini_skill,)),
    }
    with pytest.raises(CompatibilityError) as caught:
        plan_compositions(compositions)
    message = str(caught.value)
    assert "personal: skills/codex/review/SKILL.md" in message
    assert "work: skills/gemini/review/SKILL.md" in message
    assert ".agents/skills/" in message
    assert ".gemini/skills/" in message


def test_allows_gemini_only_and_claude_only_skills_with_codex_enabled(
    tmp_path: Path,
) -> None:
    gemini_only = _skill(tmp_path, "personal", "gemini-only", name="gemini-only")
    claude_only = _skill(tmp_path, "personal", "claude-only", name="claude-only")
    shared = _skill(tmp_path, "work", "shared", name="shared")
    compositions = {
        Agent.CODEX: Composition(skills=(shared,)),
        Agent.CLAUDE: Composition(skills=(shared, claude_only)),
        Agent.GEMINI: Composition(skills=(shared, gemini_only)),
    }
    check_compatibility(compositions)


def test_allows_codex_only_skill_when_gemini_is_disabled(tmp_path: Path) -> None:
    codex_only = _skill(tmp_path, "personal", "codex-only", name="codex-only")
    compositions = {
        Agent.CODEX: Composition(skills=(codex_only,)),
        Agent.CLAUDE: Composition(),
    }
    check_compatibility(compositions)
