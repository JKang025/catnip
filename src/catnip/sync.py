"""Write planned agent files safely and remove stale Catnip-marked outputs."""

import os
import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from tempfile import NamedTemporaryFile

from catnip.agents import (
    INSTRUCTION_FILES,
    MARKER,
    RULES_DIRS,
    SKILLS_DIRS,
    plan_compositions,
)
from catnip.composition import compose, load_sources
from catnip.config import load_project
from catnip.models import Artifact, Project
from catnip.snapshots import snapshots
from catnip.suite import FRONTMATTER

# Managed top-level directories whose empty subtrees can be pruned after sync.
# Never prune .catnip itself, because .catnip/config.toml lives there.
PRUNE_ROOTS = (".catnip/generated", ".agents", ".claude", ".gemini")


class SyncError(ValueError):
    """A filesystem conflict or safety failure while applying generated files."""


@dataclass(frozen=True, kw_only=True)
class SyncResult:
    written: tuple[str, ...]
    removed: tuple[str, ...]


def is_marked(path: Path) -> bool:
    """Return whether path is a regular file carrying Catnip's generated marker."""
    if path.is_symlink() or not path.is_file():
        return False
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return False
    match = FRONTMATTER.match(text)
    body = text[match.end() :] if match is not None else text
    for line in body.splitlines():
        if line.strip():
            return line.strip() == MARKER
    return False


def _skill_dir_for(destination: str) -> str | None:
    for skills_dir in SKILLS_DIRS:
        prefix = f"{skills_dir}/"
        if destination.startswith(prefix):
            name = destination[len(prefix) :].partition("/")[0]
            if name:
                return f"{skills_dir}/{name}"
    return None


def _check_destination(destination: str) -> PurePosixPath:
    path = PurePosixPath(destination)
    if (
        path.is_absolute()
        or not path.parts
        or ".." in path.parts
        or "\\" in destination
        or str(path) != destination
    ):
        raise SyncError(f"{destination!r}: expected a path within the project")
    return path


def _has_symlink_component(root: Path, relative: str) -> bool:
    current = root
    for part in PurePosixPath(relative).parts:
        current = current / part
        if current.is_symlink():
            return True
    return False


def _check_no_symlinks(root: Path, destination: str) -> None:
    path = _check_destination(destination)
    current = root
    for index, part in enumerate(path.parts):
        current = current / part
        rel = current.relative_to(root).as_posix()
        if current.is_symlink():
            raise SyncError(f"{rel}: refusing to write through symlink")
        if (
            index < len(path.parts) - 1
            and os.path.lexists(current)
            and not current.is_dir()
        ):
            raise SyncError(f"{rel}: unmarked file occupies directory path")


def _preflight(root: Path, artifacts: Sequence[Artifact]) -> tuple[set[str], set[str]]:
    """Validate every destination before changing disk.

    Returns (planned_skill_dirs, existing_marked_skill_dirs).
    """
    planned_skills: set[str] = set()
    non_skill_artifacts: list[Artifact] = []
    for artifact in artifacts:
        _check_no_symlinks(root, artifact.destination)
        skill_dir = _skill_dir_for(artifact.destination)
        if skill_dir is not None:
            planned_skills.add(skill_dir)
        else:
            non_skill_artifacts.append(artifact)

    existing_marked_skills: set[str] = set()
    for skill_dir in sorted(planned_skills):
        path = root / skill_dir
        if os.path.lexists(path):
            if path.is_symlink():
                raise SyncError(f"{skill_dir}: refusing to write through symlink")
            if not path.is_dir():
                raise SyncError(
                    f"{skill_dir}: unmarked file occupies generated skill directory"
                )
            skill_md = path / "SKILL.md"
            if skill_md.is_symlink():
                raise SyncError(
                    f"{skill_dir}/SKILL.md: refusing to write through symlink"
                )
            if not is_marked(skill_md):
                raise SyncError(
                    f"{skill_dir}: unmarked skill occupies destination. Move"
                    " handwritten content into a source or remove it first"
                )
            existing_marked_skills.add(skill_dir)

    for artifact in non_skill_artifacts:
        path = root / artifact.destination
        if os.path.lexists(path):
            if path.is_symlink():
                raise SyncError(
                    f"{artifact.destination}: refusing to write through symlink"
                )
            if path.is_dir():
                raise SyncError(
                    f"{artifact.destination}: directory occupies generated file"
                    " destination"
                )
            if not is_marked(path):
                raise SyncError(
                    f"{artifact.destination}: unmarked file occupies destination."
                    " Move handwritten content into a source or remove it first"
                )

    return planned_skills, existing_marked_skills


def _find_stale(
    root: Path, planned_paths: set[str], planned_skills: set[str]
) -> tuple[list[str], list[str]]:
    stale_files: list[str] = []
    stale_skills: list[str] = []

    for name in INSTRUCTION_FILES:
        if name not in planned_paths and is_marked(root / name):
            stale_files.append(name)

    for rules_dir in RULES_DIRS:
        if _has_symlink_component(root, rules_dir):
            continue
        base = root / rules_dir
        if not base.is_dir():
            continue
        for current, dirs, files in os.walk(base, followlinks=False):
            current_path = Path(current)
            # Never descend into symlinked subdirectories.
            dirs[:] = sorted(
                name for name in dirs if not (current_path / name).is_symlink()
            )
            for filename in sorted(files):
                file_path = current_path / filename
                rel = file_path.relative_to(root).as_posix()
                if rel not in planned_paths and is_marked(file_path):
                    stale_files.append(rel)

    for skills_dir in SKILLS_DIRS:
        if _has_symlink_component(root, skills_dir):
            continue
        base = root / skills_dir
        if not base.is_dir():
            continue
        for entry in sorted(base.iterdir()):
            if entry.is_symlink() or not entry.is_dir():
                continue
            rel = entry.relative_to(root).as_posix()
            if rel in planned_skills:
                continue
            if is_marked(entry / "SKILL.md"):
                stale_skills.append(rel)

    return stale_files, stale_skills


def _write_artifact(root: Path, artifact: Artifact) -> None:
    target = root / artifact.destination
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, delete_on_close=False) as stream:
        stream.write(artifact.content)
        stream.close()
        temp = Path(stream.name)
        temp.chmod(0o755 if artifact.executable else 0o644)
        temp.replace(target)


def _prune_empty_dirs(root: Path) -> None:
    for rel in PRUNE_ROOTS:
        if _has_symlink_component(root, rel):
            continue
        base = root / rel
        if not base.is_dir():
            continue
        for current, dirs, _ in os.walk(base, topdown=False, followlinks=False):
            current_path = Path(current)
            if current_path.is_symlink():
                continue
            # Re-check emptiness after pruning children.
            if not any(current_path.iterdir()):
                current_path.rmdir()


def apply_plan(root: Path, artifacts: Sequence[Artifact]) -> SyncResult:
    """Apply a planned artifact set to root, cleaning stale marked outputs."""
    planned_skills, existing_marked_skills = _preflight(root, artifacts)
    planned_paths = {artifact.destination for artifact in artifacts}
    stale_files, stale_skills = _find_stale(root, planned_paths, planned_skills)

    for rel in stale_files:
        (root / rel).unlink()
    for rel in stale_skills:
        shutil.rmtree(root / rel)
    for rel in sorted(existing_marked_skills):
        shutil.rmtree(root / rel)
    for artifact in artifacts:
        _write_artifact(root, artifact)
    _prune_empty_dirs(root)

    return SyncResult(
        written=tuple(sorted(planned_paths)),
        removed=tuple(sorted([*stale_files, *stale_skills])),
    )


def sync_project(project: Project) -> SyncResult:
    """Resolve, compile, validate, and apply all agent files for project."""
    with snapshots(project) as resolved:
        suites = load_sources(project, resolved)
        compositions = compose(project.config.agents, suites)
        artifacts = plan_compositions(compositions)
    return apply_plan(project.root, artifacts)


def sync_from_disk(root: Path) -> SyncResult:
    """Load .catnip/config.toml from root and sync generated outputs."""
    return sync_project(load_project(root))
