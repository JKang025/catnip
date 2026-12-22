"""Write planned agent files safely and remove stale Catnip-marked outputs."""

import difflib
import os
import shutil
import stat
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from tempfile import NamedTemporaryFile
from typing import Literal

from catnip.agents import (
    INSTRUCTION_FILES,
    MARKER,
    RULES_DIRS,
    SKILLS_DIRS,
    plan_compositions,
)
from catnip.composition import compose, load_sources
from catnip.config import load_project
from catnip.git import GitError, remote_url
from catnip.models import Artifact, LocalSource, Project
from catnip.refs import describe, resolve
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


@dataclass(frozen=True, kw_only=True)
class FileChange:
    path: str
    kind: Literal["add", "modify", "delete"]
    before: bytes | None = None
    after: bytes | None = None
    before_executable: bool = False
    after_executable: bool = False


@dataclass(frozen=True, kw_only=True)
class SourceStatus:
    alias: str
    location: str
    selector: str
    commit: str | None = None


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


def plan_project(project: Project) -> tuple[Artifact, ...]:
    """Resolve, compile, and validate all planned files without touching disk."""
    with snapshots(project) as resolved:
        suites = load_sources(project, resolved)
        compositions = compose(project.config.agents, suites)
        return plan_compositions(compositions)


def sync_project(project: Project) -> SyncResult:
    """Resolve, compile, validate, and apply all agent files for project."""
    return apply_plan(project.root, plan_project(project))


def sync_from_disk(root: Path) -> SyncResult:
    """Load .catnip/config.toml from root and sync generated outputs."""
    return sync_project(load_project(root))


def clean_project(root: Path) -> tuple[str, ...]:
    """Remove all Catnip-marked outputs while keeping user inputs and unmarked files."""
    stale_files, stale_skills = _find_stale(root, set(), set())
    for rel in stale_files:
        (root / rel).unlink()
    for rel in stale_skills:
        shutil.rmtree(root / rel)
    _prune_empty_dirs(root)
    return tuple(sorted([*stale_files, *stale_skills]))


def _is_executable(path: Path) -> bool:
    return bool(path.stat().st_mode & stat.S_IXUSR)


def _regular_files(root: Path, relative_dir: str) -> list[str]:
    base = root / relative_dir
    if not base.is_dir():
        return []
    found: list[str] = []
    for current, dirs, files in os.walk(base, followlinks=False):
        current_path = Path(current)
        dirs[:] = sorted(
            name for name in dirs if not (current_path / name).is_symlink()
        )
        for filename in sorted(files):
            file_path = current_path / filename
            if not file_path.is_symlink():
                found.append(file_path.relative_to(root).as_posix())
    return found


def diff_plan(root: Path, artifacts: Sequence[Artifact]) -> tuple[FileChange, ...]:
    """Compare planned artifacts and stale marked outputs against disk."""
    planned_skills, existing_marked_skills = _preflight(root, artifacts)
    planned_paths = {artifact.destination for artifact in artifacts}
    stale_files, stale_skills = _find_stale(root, planned_paths, planned_skills)

    changes: list[FileChange] = []
    for artifact in artifacts:
        target = root / artifact.destination
        if not target.exists():
            changes.append(
                FileChange(
                    path=artifact.destination,
                    kind="add",
                    after=artifact.content,
                    after_executable=artifact.executable,
                )
            )
            continue
        before = target.read_bytes()
        before_exec = _is_executable(target)
        if before != artifact.content or before_exec != artifact.executable:
            changes.append(
                FileChange(
                    path=artifact.destination,
                    kind="modify",
                    before=before,
                    after=artifact.content,
                    before_executable=before_exec,
                    after_executable=artifact.executable,
                )
            )

    deleted_paths: set[str] = set(stale_files)
    for skill_dir in stale_skills:
        deleted_paths.update(_regular_files(root, skill_dir))
    for skill_dir in existing_marked_skills:
        for rel in _regular_files(root, skill_dir):
            if rel not in planned_paths:
                deleted_paths.add(rel)

    for rel in sorted(deleted_paths):
        target = root / rel
        changes.append(
            FileChange(
                path=rel,
                kind="delete",
                before=target.read_bytes(),
                before_executable=_is_executable(target),
            )
        )

    return tuple(sorted(changes, key=lambda change: change.path))


def diff_project(project: Project) -> tuple[FileChange, ...]:
    """Compute file changes that sync would apply without writing anything."""
    return diff_plan(project.root, plan_project(project))


def _decode_text(data: bytes | None) -> str | None:
    if data is None:
        return ""
    if b"\x00" in data:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def format_diff(changes: Sequence[FileChange]) -> str:
    """Format FileChange records as readable unified diffs."""
    blocks: list[str] = []
    for change in changes:
        before_text = _decode_text(change.before)
        after_text = _decode_text(change.after)
        if before_text is None or after_text is None:
            verb = {"add": "added", "modify": "modified", "delete": "deleted"}[
                change.kind
            ]
            blocks.append(f"Binary file {change.path} {verb}")
            continue
        fromfile = "/dev/null" if change.kind == "add" else f"a/{change.path}"
        tofile = "/dev/null" if change.kind == "delete" else f"b/{change.path}"
        lines = list(
            difflib.unified_diff(
                before_text.splitlines(keepends=True),
                after_text.splitlines(keepends=True),
                fromfile=fromfile,
                tofile=tofile,
            )
        )
        if lines:
            blocks.append("".join(lines).rstrip("\n"))
        elif change.before_executable != change.after_executable:
            mode = "+x" if change.after_executable else "-x"
            blocks.append(f"Mode change {change.path} ({mode})")
    return "\n\n".join(blocks)


def project_status(project: Project) -> list[SourceStatus]:
    """Resolve every configured source freshly without modifying the project."""
    statuses: list[SourceStatus] = []
    for alias, source in project.config.sources.items():
        if isinstance(source, LocalSource):
            directory = project.root / source.local
            if not directory.is_dir():
                raise GitError(f"{alias}: {directory} is not a directory")
            statuses.append(
                SourceStatus(
                    alias=alias,
                    location=str(source.local),
                    selector="local",
                )
            )
            continue
        url = remote_url(project.root, source.git)
        try:
            resolved = resolve(url, source.selector)
        except GitError as error:
            raise GitError(f"{alias}: {error}") from error
        location = source.git if source.path == "." else f"{source.git} ({source.path})"
        statuses.append(
            SourceStatus(
                alias=alias,
                location=location,
                selector=describe(source.selector),
                commit=resolved.commit,
            )
        )
    return statuses
