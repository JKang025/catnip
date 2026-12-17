"""Validate decoded TOML and frontmatter before constructing frozen records."""

import re
from pathlib import Path, PurePosixPath

from catnip.models import (
    SECTIONS,
    Agent,
    Agents,
    Branch,
    Commit,
    GitSource,
    Instruction,
    LocalSource,
    ProjectConfig,
    Rule,
    Selector,
    Skill,
    Tag,
    Targets,
)

SELECTOR_KEYS = ("version", "branch", "tag", "commit")


def _table(value: object, field: str) -> dict[str, object]:
    if not isinstance(value, dict) or not all(isinstance(k, str) for k in value):
        raise ValueError(f"{field}: expected a table with string keys")
    return value


def _check_keys(data: dict[str, object], allowed: set[str], field: str) -> None:
    for key in data.keys() - allowed:
        raise ValueError(f"{field}.{key}: unknown field")


def _text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip() or "\x00" in value:
        raise ValueError(f"{field}: expected a nonempty string")
    return value


def _relative(value: object, field: str) -> str:
    text = _text(value, field)
    path = PurePosixPath(text)
    if path.is_absolute() or ".." in path.parts or "\\" in text:
        raise ValueError(f"{field}: expected a relative path within the suite")
    return text


def _agents(value: object) -> Agents:
    if not isinstance(value, list) or not value:
        raise ValueError("agents: expected a nonempty list")
    return frozenset(Agent(_text(item, "agents")) for item in value)


def _targets(data: dict[str, object]) -> Targets:
    value = data.get("agents", "all")
    return "all" if value == "all" else _agents(value)


def _commit(value: object) -> Commit:
    sha = _text(value, "commit").lower()
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("commit: expected a full hash of 40 hexadecimal digits")
    return Commit(sha)


def parse_selector(data: dict[str, object]) -> Selector:
    """Read the one selector key of a Git source, defaulting to latest."""
    present = [key for key in SELECTOR_KEYS if key in data]
    if len(present) > 1:
        raise ValueError(f"{', '.join(present)}: set only one of these keys")
    if "branch" in data:
        return Branch(_text(data["branch"], "branch"))
    if "tag" in data:
        return Tag(_text(data["tag"], "tag"))
    if "commit" in data:
        return _commit(data["commit"])
    if data.get("version", "latest") != "latest":
        raise ValueError(
            "version: expected 'latest'. Select anything else with branch, tag,"
            " or commit"
        )
    return "latest"


def _patterns(value: object, field: str) -> tuple[str, ...]:
    if isinstance(value, list):
        return tuple(_relative(item, field) for item in value)
    raise ValueError(f"{field}: expected a list of patterns")


def _source(value: object) -> GitSource | LocalSource:
    data = _table(value, "source")
    patterns = set(SECTIONS)
    instructions = _patterns(data.get("instructions", ["**"]), "instructions")
    rules = _patterns(data.get("rules", ["**"]), "rules")
    skills = _patterns(data.get("skills", ["*"]), "skills")
    if "local" in data:
        _check_keys(data, patterns | {"local"}, "source")
        return LocalSource(
            local=Path(_text(data["local"], "local")),
            instructions=instructions,
            rules=rules,
            skills=skills,
        )
    _check_keys(data, patterns | {"git", "path", *SELECTOR_KEYS}, "source")
    return GitSource(
        git=_text(data.get("git"), "git"),
        path=_relative(data.get("path", "."), "path"),
        selector=parse_selector(data),
        instructions=instructions,
        rules=rules,
        skills=skills,
    )


def parse_config(value: object) -> ProjectConfig:
    data = _table(value, "config")
    _check_keys(data, {"agents", "sources"}, "config")
    agents = _agents(data["agents"]) if "agents" in data else frozenset(Agent)
    sources: dict[str, GitSource | LocalSource] = {}
    for alias, source in _table(data.get("sources", {}), "sources").items():
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", alias):
            raise ValueError(f"Invalid source alias {alias!r}")
        try:
            sources[alias] = _source(source)
        except ValueError as error:
            raise ValueError(f"sources.{alias}: {error}") from error
    return ProjectConfig(agents=agents, sources=sources)


def _skill_name(value: object) -> str:
    # Follows https://agentskills.io/specification.
    name = _text(value, "name")
    if len(name) > 64 or not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name):
        raise ValueError(
            "name: expected 1 to 64 lowercase letters, digits, and single hyphens,"
            f" not {name!r}"
        )
    return name


def parse_instruction(path: str, body: str, frontmatter: object) -> Instruction:
    data = _table(frontmatter, "frontmatter")
    if "paths" in data:
        raise ValueError("paths: instructions always load. Move this file to rules/")
    _check_keys(data, {"agents"}, "frontmatter")
    return Instruction(path=_relative(path, "path"), body=body, agents=_targets(data))


def parse_rule(path: str, body: str, frontmatter: object) -> Rule:
    data = _table(frontmatter, "frontmatter")
    _check_keys(data, {"agents", "paths"}, "frontmatter")
    if not data.get("paths"):
        raise ValueError(
            "paths: expected a list of the files this rule applies to. To always"
            " load it, move it to instructions/"
        )
    return Rule(
        path=_relative(path, "path"),
        body=body,
        paths=_patterns(data["paths"], "paths"),
        agents=_targets(data),
    )


def parse_skill(
    path: str, body: str, frontmatter: object, resources: tuple[str, ...] = ()
) -> Skill:
    data = _table(frontmatter, "frontmatter")
    return Skill(
        path=_relative(path, "path"),
        name=_skill_name(data.get("name")),
        description=_text(data.get("description"), "description"),
        body=body,
        agents=_targets(data),
        metadata={
            k: v for k, v in data.items() if k not in {"name", "description", "agents"}
        },
        resources=tuple(_relative(path, "resource") for path in resources),
    )
