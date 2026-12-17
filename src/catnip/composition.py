"""Combine the selected parts of every source into one set per agent."""

import os
from collections.abc import Iterable, Sequence

from catnip.models import (
    LOCAL_ALIAS,
    SECTIONS,
    Agent,
    Agents,
    Composition,
    Instruction,
    Project,
    ResolvedSource,
    Rule,
    SelectedSuite,
    Skill,
    Sourced,
)
from catnip.selection import SelectionError, select
from catnip.suite import SuiteError, load_suite


class CompositionError(ValueError):
    """Sources that cannot be combined."""


def load_sources(
    project: Project, resolved: Iterable[ResolvedSource]
) -> list[SelectedSuite]:
    """Read what the project uses from each source, then its own content."""
    suites: list[SelectedSuite] = []
    for source in resolved:
        try:
            suite = select(
                load_suite(source.root), project.config.sources[source.alias]
            )
        except (SelectionError, SuiteError) as error:
            raise type(error)(f"{source.alias}: {error}") from error
        suites.append(SelectedSuite(alias=source.alias, root=source.root, suite=suite))
    local = project.root / ".catnip"
    # A project does not need content of its own.
    if any(os.path.lexists(local / section) for section in SECTIONS):
        try:
            suite = load_suite(local)
        except SuiteError as error:
            raise SuiteError(f"{LOCAL_ALIAS}: {error}") from error
        suites.append(SelectedSuite(alias=LOCAL_ALIAS, root=local, suite=suite))
    return suites


def _for_agent[T: (Instruction, Rule, Skill)](
    agent: Agent, sources: Iterable[tuple[SelectedSuite, tuple[T, ...]]]
) -> tuple[Sourced[T], ...]:
    return tuple(
        Sourced(alias=source.alias, root=source.root, item=item)
        for source, items in sources
        for item in items
        if item.agents == "all" or agent in item.agents
    )


def _check_skill_names(compositions: dict[Agent, Composition]) -> None:
    """Report every name that one agent would get from two sources."""
    clashes: dict[tuple[str, tuple[str, ...]], list[Agent]] = {}
    for agent, composition in compositions.items():
        origins: dict[str, list[str]] = {}
        for skill in composition.skills:
            origin = f"{skill.alias}: skills/{skill.item.path}/SKILL.md"
            origins.setdefault(skill.item.name, []).append(origin)
        for name, found in origins.items():
            if len(found) > 1:
                clashes.setdefault((name, tuple(found)), []).append(agent)
    if clashes:
        lines = [
            line
            for (name, found), agents in clashes.items()
            for line in (
                f"more than one skill is named {name!r} for {', '.join(agents)}",
                *(f"  {origin}" for origin in found),
            )
        ]
        lines.append("Leave one out with exclude_skills, or rename one")
        raise CompositionError("\n".join(lines))


def compose(
    agents: Agents, suites: Sequence[SelectedSuite]
) -> dict[Agent, Composition]:
    """Give each agent the items that target it, in source order."""
    compositions = {
        agent: Composition(
            instructions=_for_agent(agent, [(s, s.suite.instructions) for s in suites]),
            rules=_for_agent(agent, [(s, s.suite.rules) for s in suites]),
            skills=_for_agent(agent, [(s, s.suite.skills) for s in suites]),
        )
        # A frozenset has no stable order, so follow the order of the enum.
        for agent in Agent
        if agent in agents
    }
    _check_skill_names(compositions)
    return compositions
