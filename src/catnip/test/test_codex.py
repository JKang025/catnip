from pathlib import Path

from catnip.agents import MARKER, codex_layout
from catnip.composition import compose, load_sources
from catnip.config import load_project
from catnip.models import (
    Agent,
    Composition,
    Rule,
    Skill,
    SourcedRule,
    SourcedSkill,
)
from catnip.planning import plan
from catnip.snapshots import snapshots
from catnip.test.repository import Repository


def test_renders_example_project_for_codex(repository: Repository) -> None:
    skill = repository.root / "examples/personal/skills/code-review"
    (skill / "scripts").mkdir()
    (skill / "scripts/run.sh").write_bytes(b"#!/bin/sh\nexit 0\n")
    (skill / "scripts/run.sh").chmod(0o755)
    (skill / "assets").mkdir()
    (skill / "assets/data.bin").write_bytes(b"\x00\xff")
    repository.commit("Add bundled files")

    root = repository.root / "examples/consumer"
    config = root / ".catnip/config.toml"
    url = "https://github.com/JKang025/catnip.git"
    config.write_text(config.read_text().replace(url, repository.url))
    project = load_project(root)

    with snapshots(project) as resolved:
        suites = load_sources(project, resolved)
        compositions = compose(frozenset({Agent.CODEX}), suites)
        artifacts = plan(compositions, {Agent.CODEX: codex_layout})

    files = {artifact.destination: artifact for artifact in artifacts}
    assert sorted(files) == [
        ".agents/skills/check-example/SKILL.md",
        ".agents/skills/code-review/SKILL.md",
        ".agents/skills/code-review/assets/data.bin",
        ".agents/skills/code-review/scripts/run.sh",
        ".agents/skills/write-tests/SKILL.md",
        ".catnip/generated/rules/personal/languages/python.md",
        "AGENTS.md",
    ]

    assert (
        files["AGENTS.md"].content.decode()
        == f"""\
{MARKER}

Explain constraints that a reader cannot infer from the code.

Include a summary and a reproducible test plan in each pull request.

Keep generated examples small enough to compare by hand.

## Rules

- Before working on files matching `**/*.py`, read `.catnip/generated/rules/personal/languages/python.md`.
"""
    )
    assert files["AGENTS.md"].origins == (
        "personal: instructions/general/comments.md",
        "work: instructions/conventions.md",
        "local: instructions/project.md",
        "personal: rules/languages/python.md",
    )

    assert (
        files[".catnip/generated/rules/personal/languages/python.md"].content.decode()
        == f"""\
{MARKER}

Keep unit tests in a test/ directory beside the Python module they cover.
"""
    )

    assert (
        files[".agents/skills/code-review/SKILL.md"].content.decode()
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

    script = files[".agents/skills/code-review/scripts/run.sh"]
    assert (script.content, script.executable) == (b"#!/bin/sh\nexit 0\n", True)
    data = files[".agents/skills/code-review/assets/data.bin"]
    assert (data.content, data.executable) == (b"\x00\xff", False)


def test_codex_omits_empty_agents_md() -> None:
    assert list(codex_layout(Composition())) == []


def test_codex_renders_rules_without_instructions_and_multiple_paths(
    tmp_path: Path,
) -> None:
    rule = SourcedRule(
        alias="work",
        root=tmp_path,
        item=Rule(
            path="python.md",
            body="Use strict types.\n",
            paths=("**/*.py", "pyproject.toml"),
        ),
    )
    files = {
        artifact.destination: artifact
        for artifact in codex_layout(Composition(rules=(rule,)))
    }
    assert (
        files["AGENTS.md"].content.decode()
        == f"""\
{MARKER}

## Rules

- Before working on files matching `**/*.py`, `pyproject.toml`, read `.catnip/generated/rules/work/python.md`.
"""
    )
    assert files["AGENTS.md"].origins == ("work: rules/python.md",)


def test_codex_keeps_standard_skill_metadata_and_drops_claude_only_keys(
    tmp_path: Path,
) -> None:
    skill = SourcedSkill(
        alias="personal",
        root=tmp_path,
        item=Skill(
            path="review",
            name="review",
            description="Review pull requests.",
            body="Check edge cases.",
            metadata={
                "license": "MIT",
                "compatibility": "Requires git",
                "metadata": {"author": "team"},
                "allowed-tools": ["Read", "Grep"],
                "disable-model-invocation": True,
                "context": "fork",
            },
        ),
    )
    (artifact,) = codex_layout(Composition(skills=(skill,)))
    assert (
        artifact.content.decode()
        == f"""\
---
name: review
description: Review pull requests.
license: MIT
compatibility: Requires git
metadata:
  author: team
allowed-tools:
- Read
- Grep
---
{MARKER}

Check edge cases.
"""
    )
