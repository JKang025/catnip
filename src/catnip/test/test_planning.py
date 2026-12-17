from collections.abc import Iterator
from pathlib import Path

import pytest

from catnip.composition import compose, load_sources
from catnip.config import load_project
from catnip.models import Agent, Artifact, Composition, Project
from catnip.planning import Layout, PlanError, bundled_files, plan
from catnip.snapshots import snapshots
from catnip.test.repository import Repository


def layout(instructions: str, rules: str, skills: str) -> Layout:
    """Stand in for the agent formats that Phase 4 adds."""

    def render(composition: Composition) -> Iterator[Artifact]:
        yield Artifact(
            destination=instructions,
            content="".join(
                found.item.body for found in composition.instructions
            ).encode(),
            origins=tuple(
                f"{found.alias}: instructions/{found.item.path}"
                for found in composition.instructions
            ),
        )
        for rule in composition.rules:
            yield Artifact(
                destination=f"{rules}/{rule.alias}/{rule.item.path}",
                content=rule.item.body.encode(),
                origins=(f"{rule.alias}: rules/{rule.item.path}",),
            )
        for skill in composition.skills:
            yield Artifact(
                destination=f"{skills}/{skill.item.name}/SKILL.md",
                content=skill.item.body.encode(),
                origins=(f"{skill.alias}: skills/{skill.item.path}/SKILL.md",),
            )
            yield from bundled_files(skill, skills)

    return render


GENERATED = ".catnip/generated/rules"
LAYOUTS = {
    Agent.CODEX: layout("AGENTS.md", GENERATED, ".agents/skills"),
    Agent.CLAUDE: layout("CLAUDE.md", ".claude/rules", ".claude/skills"),
    Agent.GEMINI: layout("GEMINI.md", GENERATED, ".gemini/skills"),
}


def contents(root: Path) -> dict[Path, bytes]:
    return {path: path.read_bytes() for path in root.rglob("*") if path.is_file()}


def plan_project(project: Project) -> tuple[Artifact, ...]:
    with snapshots(project) as resolved:
        suites = load_sources(project, resolved)
        result = plan(compose(project.config.agents, suites), LAYOUTS)
        roots = [source.root for source in resolved]
    assert roots and not any(root.exists() for root in roots)
    return result


@pytest.fixture
def project(repository: Repository) -> Project:
    """The example consumer, reading the temporary repository."""
    skill = repository.root / "examples/personal/skills/code-review"
    (skill / "scripts").mkdir()
    (skill / "scripts/run.sh").write_bytes(b"#!/bin/sh\r\n")
    (skill / "scripts/run.sh").chmod(0o755)
    (skill / "data.bin").write_bytes(b"\x00\xff")
    repository.commit("Bundle files")
    root = repository.root / "examples/consumer"
    config = root / ".catnip/config.toml"
    url = "https://github.com/JKang025/catnip.git"
    config.write_text(config.read_text().replace(url, repository.url))
    return load_project(root)


def test_plans_the_example_project_without_writing(project: Project) -> None:
    before = contents(project.root)
    result = plan_project(project)
    assert contents(project.root) == before
    skills = [
        f"{directory}/{path}"
        for directory in (".agents/skills", ".claude/skills", ".gemini/skills")
        for path in (
            "check-example/SKILL.md",
            "code-review/SKILL.md",
            "code-review/data.bin",
            "code-review/scripts/run.sh",
            "write-tests/SKILL.md",
        )
    ]
    assert [artifact.destination for artifact in result] == sorted(
        [
            *skills,
            ".catnip/generated/rules/personal/languages/python.md",
            ".claude/rules/personal/languages/python.md",
            "AGENTS.md",
            "CLAUDE.md",
            "GEMINI.md",
        ]
    )
    files = {artifact.destination: artifact for artifact in result}
    assert files["AGENTS.md"].origins == (
        "personal: instructions/general/comments.md",
        "work: instructions/conventions.md",
        "local: instructions/project.md",
    )
    script = files[".claude/skills/code-review/scripts/run.sh"]
    assert (script.content, script.executable) == (b"#!/bin/sh\r\n", True)
    assert script.origins == ("personal: skills/code-review/scripts/run.sh",)
    data = files[".claude/skills/code-review/data.bin"]
    assert (data.content, data.executable) == (b"\x00\xff", False)


def test_equal_inputs_give_equal_plans(project: Project) -> None:
    assert plan_project(project) == plan_project(project)


def combine(*artifacts: Artifact) -> tuple[Artifact, ...]:
    """Plan one artifact for each agent."""
    agents = list(Agent)[: len(artifacts)]

    def returning(artifact: Artifact) -> Layout:
        return lambda _: [artifact]

    return plan(
        dict.fromkeys(agents, Composition()),
        {
            agent: returning(artifact)
            for agent, artifact in zip(agents, artifacts, strict=True)
        },
    )


def artifact(
    destination: str, content: bytes = b"", origin: str = "a", executable: bool = False
) -> Artifact:
    return Artifact(
        destination=destination,
        content=content,
        origins=(origin,),
        executable=executable,
    )


def test_agents_share_an_identical_file() -> None:
    (shared,) = combine(
        artifact("a.md", origin="x"),
        artifact("a.md", origin="y"),
        artifact("a.md", origin="x"),
    )
    assert shared.origins == ("x", "y")


@pytest.mark.parametrize(
    "other",
    [
        artifact("rules/a.md", b"other", "b"),
        artifact("rules/a.md", origin="b", executable=True),
        artifact("Rules/A.md", origin="b"),
    ],
)
def test_rejects_two_files_at_one_path(other: Artifact) -> None:
    with pytest.raises(PlanError) as caught:
        combine(artifact("rules/a.md"), other)
    assert str(caught.value) == (
        "two generated files need the same path\n"
        f"  rules/a.md from a\n  {other.destination} from b"
    )


@pytest.mark.parametrize("destination", ["a", "A", "a/b"])
def test_rejects_file_where_another_needs_a_folder(destination: str) -> None:
    with pytest.raises(PlanError, match="a generated file is also a folder"):
        combine(artifact("a/b/c"), artifact(destination))


@pytest.mark.parametrize(
    "destination", ["", ".", "/a", "../a", "a/../../b", "a\\b", "a//b", "./a"]
)
def test_rejects_destinations_outside_the_project(destination: str) -> None:
    with pytest.raises(PlanError, match="expected a path within the project"):
        combine(artifact(destination))
