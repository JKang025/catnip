"""Turn a project's sources into suite directories for one run."""

from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory

from catnip.git import GitError, fetch_snapshot, remote_url
from catnip.models import GitSource, LocalSource, Project, ResolvedSource


def _local(root: Path, alias: str, source: LocalSource) -> ResolvedSource:
    directory = root / source.local
    if not directory.is_dir():
        raise GitError(f"{alias}: {directory} is not a directory")
    return ResolvedSource(alias=alias, root=directory)


def _fetch(
    url: str, sources: dict[str, GitSource], into: Path
) -> Generator[ResolvedSource, None, None]:
    """Fetch the default branch once for every source in a repository."""
    paths = {alias: str(PurePosixPath(item.path)) for alias, item in sources.items()}
    try:
        commit = fetch_snapshot(url, "HEAD", sorted(set(paths.values())), into)
    except GitError as error:
        raise GitError(f"{', '.join(sources)}: {error}") from error
    for alias, path in paths.items():
        if not (into / path).is_dir():
            raise GitError(f"{alias}: {path} not found at {commit[:7]} (latest)")
        yield ResolvedSource(alias=alias, root=into / path, commit=commit)


@contextmanager
def snapshots(project: Project) -> Generator[list[ResolvedSource], None, None]:
    """Yield one directory per source in config order, then delete any fetched."""
    resolved: dict[str, ResolvedSource] = {}
    fetches: dict[str, dict[str, GitSource]] = {}
    for alias, source in project.config.sources.items():
        if isinstance(source, LocalSource):
            resolved[alias] = _local(project.root, alias, source)
        else:
            url = remote_url(project.root, source.git)
            fetches.setdefault(url, {})[alias] = source
    with TemporaryDirectory(prefix="catnip-") as temporary:
        for index, (url, sources) in enumerate(fetches.items()):
            into = Path(temporary) / str(index)
            into.mkdir()
            for item in _fetch(url, sources, into):
                resolved[item.alias] = item
        yield [resolved[alias] for alias in project.config.sources]
