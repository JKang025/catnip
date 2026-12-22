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


# The folders of a suite. Each holds one kind of content.
SECTIONS = ("instructions", "rules", "skills")

# Names the project's own content in messages and generated paths.
LOCAL_ALIAS = "local"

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


# "latest" is the newest commit on the default branch. Only Commit never moves.
type Selector = Literal["latest"] | Branch | Tag | Commit


@dataclass(frozen=True, kw_only=True)
class Selection:
    """Patterns relative to the directory of each kind of content."""

    instructions: tuple[str, ...] = ("**",)
    rules: tuple[str, ...] = ("**",)
    skills: tuple[str, ...] = ("**",)
    exclude_instructions: tuple[str, ...] = ()
    exclude_rules: tuple[str, ...] = ()
    exclude_skills: tuple[str, ...] = ()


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
    """Markdown that an agent always loads."""

    path: str
    body: str
    agents: Targets = "all"


@dataclass(frozen=True, kw_only=True)
class Rule:
    """Markdown that an agent loads when working on files that match paths."""

    path: str
    body: str
    paths: tuple[str, ...]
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
    rules: tuple[Rule, ...] = ()
    skills: tuple[Skill, ...] = ()


@dataclass(frozen=True, kw_only=True)
class SelectedSuite:
    """The parts of one source that the project uses."""

    alias: str
    root: Path
    suite: Suite


@dataclass(frozen=True, kw_only=True)
class SourcedInstruction:
    """An instruction with the source it came from."""

    alias: str
    root: Path
    item: Instruction


@dataclass(frozen=True, kw_only=True)
class SourcedRule:
    """A rule with the source it came from."""

    alias: str
    root: Path
    item: Rule


@dataclass(frozen=True, kw_only=True)
class SourcedSkill:
    """A skill with the source it came from."""

    alias: str
    root: Path
    item: Skill


type Sourced = SourcedInstruction | SourcedRule | SourcedSkill


@dataclass(frozen=True, kw_only=True)
class Composition:
    """Everything one agent gets, in order."""

    instructions: tuple[SourcedInstruction, ...] = ()
    rules: tuple[SourcedRule, ...] = ()
    skills: tuple[SourcedSkill, ...] = ()


@dataclass(frozen=True, kw_only=True)
class Artifact:
    """A planned file, with input paths for diagnostics."""

    destination: str
    content: bytes
    origins: tuple[str, ...]
    executable: bool = False
