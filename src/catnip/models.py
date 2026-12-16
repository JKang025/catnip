"""Project settings and in-memory records for suite compilation."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType
from typing import Literal


class Agent(StrEnum):
    CODEX = "codex"
    CLAUDE = "claude"
    GEMINI = "gemini"


# The newest commit on the default branch.
type Version = Literal["latest"]
type Agents = frozenset[Agent]
type Targets = Literal["all"] | Agents


@dataclass(frozen=True)
class Branch:
    name: str


@dataclass(frozen=True)
class Tag:
    name: str


@dataclass(frozen=True)
class Commit:
    sha: str


# A number is a release. "head" is the default branch.
type Selector = int | Literal["latest", "head"] | Branch | Tag | Commit


@dataclass(frozen=True, kw_only=True)
class Selection:
    """Patterns relative to the instructions and skills directories."""

    instructions: tuple[str, ...] = ("**",)
    skills: tuple[str, ...] = ("*",)


@dataclass(frozen=True, kw_only=True)
class GitSource(Selection):
    git: str
    path: str = "."
    selector: Selector = "latest"


@dataclass(frozen=True, kw_only=True)
class LocalSource(Selection):
    """An unversioned directory, possibly outside the consumer project."""

    local: Path


@dataclass(frozen=True, kw_only=True)
class ProjectConfig:
    agents: Agents = frozenset(Agent)
    # Mapping order is the composition order. Each key is the local source alias.
    sources: Mapping[str, GitSource | LocalSource] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "sources", MappingProxyType(dict(self.sources)))


@dataclass(frozen=True, kw_only=True)
class Project:
    root: Path
    config: ProjectConfig


@dataclass(frozen=True, kw_only=True)
class ResolvedSource:
    alias: str
    root: Path
    commit: str | None = None


@dataclass(frozen=True, kw_only=True)
class Instruction:
    path: str
    body: str
    agents: Targets = "all"


@dataclass(frozen=True, kw_only=True)
class Skill:
    """A folder under skills/. Its path can differ from its name."""

    path: str
    name: str
    description: str
    body: str
    agents: Targets = "all"
    resources: tuple[str, ...] = ()
    metadata: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "metadata", MappingProxyType(dict(self.metadata)))


@dataclass(frozen=True, kw_only=True)
class Suite:
    instructions: tuple[Instruction, ...] = ()
    skills: tuple[Skill, ...] = ()


@dataclass(frozen=True, kw_only=True)
class Artifact:
    """A planned file, with input paths for diagnostics."""

    destination: str
    content: bytes
    origins: tuple[str, ...]
    executable: bool = False
