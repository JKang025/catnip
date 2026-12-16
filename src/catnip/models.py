"""Project settings and in-memory records for suite compilation."""

from collections.abc import Mapping
from enum import StrEnum
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, PlainSerializer


class Agent(StrEnum):
    CODEX = "codex"
    CLAUDE = "claude"
    GEMINI = "gemini"


type Release = Annotated[int, Field(strict=True, gt=0)]
type Version = Release | Literal["latest", "head"]
type Alias = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$")]
type NonBlank = Annotated[str, Field(pattern=r"\S")]


def _relative(value: str) -> str:
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts or "\\" in value or "\x00" in value:
        raise ValueError("expected a relative path within the suite")
    return value


type RelativePath = Annotated[NonBlank, AfterValidator(_relative)]
type Agents = Annotated[frozenset[Agent], Field(min_length=1)]
type Targets = Literal["all"] | Agents


# Pydantic freezes field assignments but leaves dictionaries mutable.
type ReadOnlyMap[K, V] = Annotated[
    Mapping[K, V],
    AfterValidator(MappingProxyType),
    PlainSerializer(dict),
]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Selection(Record):
    """Patterns relative to the instructions and skills directories."""

    instructions: tuple[RelativePath, ...] = ("**",)
    skills: tuple[RelativePath, ...] = ("*",)


class GitSource(Selection):
    git: NonBlank
    path: RelativePath = "."
    version: Version = "latest"


class LocalSource(Selection):
    """An unversioned directory, possibly outside the consumer project."""

    local: Path


class ProjectConfig(Record):
    agents: Agents = frozenset(Agent)
    # Mapping order is the composition order. Each key is the local source alias.
    sources: ReadOnlyMap[Alias, GitSource | LocalSource] = Field(
        default_factory=dict, validate_default=True
    )


class Project(Record):
    root: Path
    config: ProjectConfig


class ResolvedSource(Record):
    alias: Alias
    root: Path
    commit: str | None = None
    release: Release | None = None


class Instruction(Record):
    path: RelativePath
    body: str
    agents: Targets = "all"


class Skill(Record):
    name: NonBlank
    description: NonBlank
    body: str
    agents: Targets = "all"
    metadata: ReadOnlyMap[str, object] = Field(
        default_factory=dict, validate_default=True
    )
    resources: tuple[RelativePath, ...] = ()


class Suite(Record):
    instructions: tuple[Instruction, ...] = ()
    skills: tuple[Skill, ...] = ()


class Artifact(Record):
    """A planned file, with input paths for diagnostics."""

    destination: RelativePath
    content: bytes
    origins: tuple[str, ...]
    executable: bool = False
