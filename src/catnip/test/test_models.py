import tomllib
from pathlib import Path
from types import MappingProxyType

import pytest
from pydantic import ValidationError

from catnip.models import Agent, GitSource, Instruction, ProjectConfig, Skill, Version


def test_consumer_example_selects_two_suites_from_one_repo() -> None:
    root = Path(__file__).resolve().parents[3]
    data = (root / "examples/consumer/.catnip/config.toml").read_text()
    config = ProjectConfig.model_validate(tomllib.loads(data))
    assert list(config.sources) == ["personal", "work"]
    personal, work = config.sources.values()
    assert isinstance(personal, GitSource) and isinstance(work, GitSource)
    assert personal.git == work.git
    assert personal.path != work.path
    assert personal.version == work.version == "head"


def test_default_targets_and_selection() -> None:
    assert ProjectConfig().agents == frozenset(Agent)
    assert Instruction(path="comments.md", body="Explain why.").agents == "all"
    source = GitSource(git="repo")
    assert (source.version, source.path) == ("latest", ".")
    assert (source.instructions, source.skills) == (("**",), ("*",))


@pytest.mark.parametrize("selector", [1, 10, "latest", "head"])
def test_selectors(selector: Version) -> None:
    assert GitSource(git="repo", version=selector).version == selector


@pytest.mark.parametrize("selector", [0, -1, True, 2.5, "1", "v1", "main"])
def test_invalid_selector(selector: object) -> None:
    with pytest.raises(ValidationError):
        GitSource.model_validate({"git": "repo", "version": selector})


@pytest.mark.parametrize("alias", ["", "my suite", "../root", "-x"])
def test_invalid_alias(alias: str) -> None:
    with pytest.raises(ValidationError):
        ProjectConfig.model_validate({"sources": {alias: {"git": "repo"}}})


@pytest.mark.parametrize("agents", [[], ["unknown"], "codex"])
def test_invalid_targets(agents: object) -> None:
    with pytest.raises(ValidationError):
        Skill.model_validate(
            {
                "name": "review",
                "description": "Review code",
                "body": "",
                "agents": agents,
            }
        )


@pytest.mark.parametrize("path", ["/outside", "nested/../outside", r"..\outside"])
def test_git_paths_stay_in_repo(path: str) -> None:
    with pytest.raises(ValidationError):
        GitSource(git="repo", path=path)


def test_local_sources_cannot_be_pinned() -> None:
    with pytest.raises(ValidationError):
        ProjectConfig.model_validate(
            {"sources": {"dev": {"local": "../dev", "version": 2}}}
        )


def test_source_mapping_is_read_only_and_round_trips() -> None:
    config = ProjectConfig.model_validate({"sources": {"work": {"git": "repo"}}})
    assert isinstance(config.sources, MappingProxyType)
    assert isinstance(ProjectConfig().sources, MappingProxyType)
    assert ProjectConfig.model_validate_json(config.model_dump_json()) == config


def test_skill_metadata_is_a_read_only_snapshot() -> None:
    metadata = {"owner": "team"}
    skill = Skill(name="check", description="Check changes", body="", metadata=metadata)
    metadata["owner"] = "other"
    assert isinstance(skill.metadata, MappingProxyType)
    assert skill.metadata["owner"] == "team"
