"""Turn a project's sources into suite directories for one run."""

from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory

from catnip.git import GitError, fetch_snapshot, remote_url
from catnip.models import GitSource, LocalSource, Project, ResolvedSource
from catnip.refs import Resolved, describe, resolve


@contextmanager
def _naming(*aliases: str) -> Generator[None, None, None]:
    try:
        yield
    except GitError as error:
        raise GitError(f"{', '.join(aliases)}: {error}") from error


def _local(root: Path, source: LocalSource) -> Path:
    directory = root / source.local
    if not directory.is_dir():
        raise GitError(f"{directory} is not a directory")
    return directory


def _fetch(
    url: str, sources: dict[str, tuple[GitSource, Resolved]], into: Path
) -> Generator[ResolvedSource, None, None]:
    """Fetch one commit for every source that selects it."""
    paths = {
        alias: str(PurePosixPath(source.path)) for alias, (source, _) in sources.items()
    }
    target = next(iter(sources.values()))[1]
    with _naming(*sources):
        commit = fetch_snapshot(url, target.ref, sorted(set(paths.values())), into)
        if commit != target.commit:
            raise GitError(f"{target.ref} moved during the fetch. Try again")
    for alias, (source, _) in sources.items():
        root = into / paths[alias]
        if not root.is_dir():
            label = describe(source.selector)
            raise GitError(
                f"{alias}: {paths[alias]} not found at {commit[:7]} ({label})"
            )
        yield ResolvedSource(alias=alias, root=root, commit=commit)


@contextmanager
def snapshots(project: Project) -> Generator[list[ResolvedSource], None, None]:
    """Yield one directory per source in config order, then delete any fetched."""
    found: dict[str, ResolvedSource] = {}
    fetches: dict[tuple[str, str], dict[str, tuple[GitSource, Resolved]]] = {}
    for alias, source in project.config.sources.items():
        with _naming(alias):
            if isinstance(source, LocalSource):
                root = _local(project.root, source)
                found[alias] = ResolvedSource(alias=alias, root=root)
            else:
                url = remote_url(project.root, source.git)
                resolved = resolve(url, source.selector)
                group = fetches.setdefault((url, resolved.commit), {})
                group[alias] = (source, resolved)
    with TemporaryDirectory(prefix="catnip-") as temporary:
        for index, ((url, _), sources) in enumerate(fetches.items()):
            into = Path(temporary) / str(index)
            into.mkdir()
            for item in _fetch(url, sources, into):
                found[item.alias] = item
        yield [found[alias] for alias in project.config.sources]
