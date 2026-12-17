"""Plan every generated file in memory before anything is written."""

import unicodedata
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import replace
from pathlib import PurePosixPath

from catnip.models import Agent, Artifact, Composition, Skill, Sourced

# Turns one agent's content into the files that agent reads.
type Layout = Callable[[Composition], Iterable[Artifact]]


class PlanError(ValueError):
    """Generated files that cannot exist together."""


def bundled_files(skill: Sourced[Skill], directory: str) -> Iterator[Artifact]:
    """Copy a skill's other files unchanged into its generated folder.

    Read them now, because a fetched suite is deleted before files are written.
    """
    folder = skill.root / "skills" / skill.item.path
    for name in skill.item.resources:
        file = folder / name
        yield Artifact(
            destination=f"{directory}/{skill.item.name}/{name}",
            content=file.read_bytes(),
            origins=(f"{skill.alias}: skills/{skill.item.path}/{name}",),
            executable=bool(file.stat().st_mode & 0o100),
        )


def _key(destination: str) -> str:
    """Return one key for names that some file systems treat as the same file."""
    return unicodedata.normalize("NFC", destination).casefold()


def _check_destination(destination: str) -> None:
    path = PurePosixPath(destination)
    if (
        path.is_absolute()
        or not path.parts
        or ".." in path.parts
        or "\\" in destination
        or str(path) != destination
    ):
        raise PlanError(f"{destination!r}: expected a path within the project")


def _conflict(first: Artifact, second: Artifact, reason: str) -> PlanError:
    lines = [
        f"  {artifact.destination} from {', '.join(artifact.origins)}"
        for artifact in (first, second)
    ]
    return PlanError("\n".join([reason, *lines]))


def _merge(first: Artifact, second: Artifact) -> Artifact:
    """Combine two plans for one file, which agents can share if it is identical."""
    origins = tuple(dict.fromkeys(first.origins + second.origins))
    if replace(first, origins=origins) != replace(second, origins=origins):
        raise _conflict(first, second, "two generated files need the same path")
    return replace(first, origins=origins)


def plan(
    compositions: Mapping[Agent, Composition], layouts: Mapping[Agent, Layout]
) -> tuple[Artifact, ...]:
    """Return each generated file once, sorted by destination."""
    files: dict[str, Artifact] = {}
    for agent, composition in compositions.items():
        for artifact in layouts[agent](composition):
            _check_destination(artifact.destination)
            key = _key(artifact.destination)
            files[key] = _merge(files[key], artifact) if key in files else artifact
    for key, artifact in files.items():
        for parent in PurePosixPath(key).parents:
            if str(parent) in files:
                raise _conflict(
                    files[str(parent)], artifact, "a generated file is also a folder"
                )
    return tuple(sorted(files.values(), key=lambda artifact: artifact.destination))
