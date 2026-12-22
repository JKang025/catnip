from dataclasses import FrozenInstanceError
from types import MappingProxyType

import pytest

from catnip.models import Agent, GitSource, Instruction, ProjectConfig, Skill


def test_default_targets_and_selection() -> None:
    assert ProjectConfig().agents == frozenset(Agent)
    assert Instruction(path="comments.md", body="Explain why.").agents == "all"
    source = GitSource(git="repo")
    assert (source.selector, source.path) == ("latest", ".")
    assert (source.instructions, source.rules) == (("**",), ("**",))
    assert source.skills == ("**",)
    assert source.exclude_skills == ()


@pytest.mark.parametrize("attribute", ["selector", "path"])
def test_records_are_frozen(attribute: str) -> None:
    with pytest.raises(FrozenInstanceError):
        setattr(GitSource(git="repo"), attribute, "changed")


def test_source_mapping_is_a_read_only_snapshot() -> None:
    sources = {"work": GitSource(git="repo")}
    config = ProjectConfig(sources=sources)
    sources.clear()
    assert "work" in config.sources
    assert isinstance(config.sources, MappingProxyType)
    assert isinstance(ProjectConfig().sources, MappingProxyType)


def test_skill_metadata_is_a_read_only_snapshot() -> None:
    metadata = {"owner": "team"}
    skill = Skill(
        path="check",
        name="check",
        description="Check changes",
        body="",
        metadata=metadata,
    )
    metadata["owner"] = "other"
    assert isinstance(skill.metadata, MappingProxyType)
    assert skill.metadata["owner"] == "team"
