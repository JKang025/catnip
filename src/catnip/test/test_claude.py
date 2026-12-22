from pathlib import Path

from catnip.agents import MARKER, claude_layout
from catnip.composition import compose, load_sources
from catnip.config import load_project
from catnip.models import Agent, Composition, Rule, SelectedSuite, SourcedRule
from catnip.planning import plan
from catnip.snapshots import snapshots
from catnip.suite import load_suite
from catnip.test.repository import Repository


def test_renders_example_project_for_claude(repository: Repository) -> None:
    skill = repository.root / "examples/personal/skills/code-review"
    (skill / "scripts").mkdir()
    (skill / "scripts/check.sh").write_bytes(b"#!/bin/sh\necho ok\n")
    (skill / "scripts/check.sh").chmod(0o755)
    repository.commit("Add bundled script")

    root = repository.root / "examples/consumer"
    config = root / ".catnip/config.toml"
    url = "https://github.com/JKang025/catnip.git"
    config.write_text(config.read_text().replace(url, repository.url))
    project = load_project(root)

    with snapshots(project) as resolved:
        suites = load_sources(project, resolved)
        compositions = compose(frozenset({Agent.CLAUDE}), suites)
        artifacts = plan(compositions, {Agent.CLAUDE: claude_layout})

    files = {artifact.destination: artifact for artifact in artifacts}
    assert sorted(files) == [
        ".claude/rules/personal/languages/python.md",
        ".claude/skills/check-example/SKILL.md",
        ".claude/skills/code-review/SKILL.md",
        ".claude/skills/code-review/scripts/check.sh",
        ".claude/skills/write-tests/SKILL.md",
        "CLAUDE.md",
    ]

    assert (
        files["CLAUDE.md"].content.decode()
        == f"""\
{MARKER}

Explain constraints that a reader cannot infer from the code.

Include a summary and a reproducible test plan in each pull request.

Keep generated examples small enough to compare by hand.
"""
    )
    assert files["CLAUDE.md"].origins == (
        "personal: instructions/general/comments.md",
        "work: instructions/conventions.md",
        "local: instructions/project.md",
    )

    assert (
        files[".claude/rules/personal/languages/python.md"].content.decode()
        == f"""\
---
paths:
- '**/*.py'
---
{MARKER}

Keep unit tests in a test/ directory beside the Python module they cover.
"""
    )
    assert files[".claude/rules/personal/languages/python.md"].origins == (
        "personal: rules/languages/python.md",
    )

    script = files[".claude/skills/code-review/scripts/check.sh"]
    assert (script.content, script.executable) == (b"#!/bin/sh\necho ok\n", True)


def test_claude_omits_claude_md_when_only_rules_exist(tmp_path: Path) -> None:
    rule = SourcedRule(
        alias="personal",
        root=tmp_path,
        item=Rule(
            path="rust.md",
            body="Avoid unwrap in production code.",
            paths=("**/*.rs", "Cargo.toml"),
            agents=frozenset({Agent.CLAUDE}),
        ),
    )
    artifacts = claude_layout(Composition(rules=(rule,)))
    assert [artifact.destination for artifact in artifacts] == [
        ".claude/rules/personal/rust.md"
    ]
    assert (
        artifacts[0].content.decode()
        == f"""\
---
paths:
- '**/*.rs'
- Cargo.toml
---
{MARKER}

Avoid unwrap in production code.
"""
    )


def test_claude_preserves_supported_metadata_and_strips_catnip_fields(
    tmp_path: Path,
) -> None:
    skill_dir = tmp_path / "skills/deploy"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        """\
---
name: deploy
description: Deploy the service safely.
agents: [claude]
license: Apache-2.0
allowed-tools:
  - Read
  - Bash(git status)
disable-model-invocation: true
user-invocable: true
argument-hint: "<env>"
model: sonnet
effort: high
context: fork
agent: Plan
paths:
  - "infra/**"
unknown-tool-field: drop-me
---
Run preflight checks before deploying.
"""
    )
    suite = load_suite(tmp_path)
    compositions = compose(
        frozenset({Agent.CLAUDE}),
        [SelectedSuite(alias="work", root=tmp_path, suite=suite)],
    )
    (artifact,) = claude_layout(compositions[Agent.CLAUDE])
    assert (
        artifact.content.decode()
        == f"""\
---
name: deploy
description: Deploy the service safely.
license: Apache-2.0
allowed-tools:
- Read
- Bash(git status)
disable-model-invocation: true
user-invocable: true
argument-hint: <env>
model: sonnet
effort: high
context: fork
agent: Plan
paths:
- infra/**
---
{MARKER}

Run preflight checks before deploying.
"""
    )
