"""Turn a project's sources into suite directories for one run."""

from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory

from catnip.git import GitError, fetch_snapshot, remote_url
from catnip.models import GitSource, LocalSource, Project, ResolvedSource, Version


def _ref(version: Version) -> str:
    if version == "latest":
        raise GitError("version = 'latest' is not supported yet")
    return "HEAD" if version == "head" else f"refs/tags/v{version}"


def _local(root: Path, alias: str, source: LocalSource) -> ResolvedSource:
    directory = root / source.local
    if not directory.is_dir():
        raise GitError(f"{alias}: {directory} is not a directory")
    return ResolvedSource(alias=alias, root=directory)


def _fetch(
    url: str, version: Version, sources: dict[str, GitSource], into: Path
) -> Generator[ResolvedSource, None, None]:
    """Fetch one commit for every source that selects it."""
    paths = {alias: str(PurePosixPath(item.path)) for alias, item in sources.items()}
    try:
        commit = fetch_snapshot(url, _ref(version), sorted(set(paths.values())), into)
    except GitError as error:
        raise GitError(f"{', '.join(sources)}: {error}") from error
    release = version if isinstance(version, int) else None
    label = version if release is None else f"v{release}"
    for alias, path in paths.items():
        if not (into / path).is_dir():
            raise GitError(f"{alias}: {path} not found at {commit[:7]} ({label})")
        yield ResolvedSource(
            alias=alias, root=into / path, commit=commit, release=release
        )


@contextmanager
def snapshots(project: Project) -> Generator[list[ResolvedSource], None, None]:
    """Yield one directory per source in config order, then delete any fetched."""
    resolved: dict[str, ResolvedSource] = {}
    fetches: dict[tuple[str, Version], dict[str, GitSource]] = {}
    for alias, source in project.config.sources.items():
        if isinstance(source, LocalSource):
            resolved[alias] = _local(project.root, alias, source)
        else:
            key = (remote_url(project.root, source.git), source.version)
            fetches.setdefault(key, {})[alias] = source
    with TemporaryDirectory(prefix="catnip-") as temporary:
        for index, ((url, version), sources) in enumerate(fetches.items()):
            into = Path(temporary) / str(index)
            into.mkdir()
            for item in _fetch(url, version, sources, into):
                resolved[item.alias] = item
        yield [resolved[alias] for alias in project.config.sources]
