from pathlib import Path

import pytest

from catnip.git import GitError
from catnip.models import GitSource, LocalSource, Project, ProjectConfig
from catnip.snapshots import snapshots
from catnip.suite import load_suite
from catnip.test.repository import Repository


def project(root: Path, **sources: GitSource | LocalSource) -> Project:
    return Project(root=root, config=ProjectConfig(sources=sources))


def test_two_suites_share_one_fetch(repository: Repository, tmp_path: Path) -> None:
    config = project(
        tmp_path,
        personal=GitSource(git=repository.url, path="examples/personal", version=1),
        work=GitSource(git=repository.url, path="./examples/work/", version=1),
    )
    with snapshots(config) as (personal, work):
        assert (personal.alias, work.alias) == ("personal", "work")
        assert personal.root.parent == work.root.parent
        assert personal.commit == work.commit == repository.git("rev-parse", "v1")
        assert personal.release == work.release == 1
        assert load_suite(personal.root).skills[0].name == "code-review"
        assert load_suite(work.root).skills[0].name == "write-tests"


def test_mixed_sources_keep_config_order(
    repository: Repository, tmp_path: Path
) -> None:
    (tmp_path / "dev").mkdir()
    config = project(
        tmp_path / "project",
        head=GitSource(git=repository.url, version="head"),
        dev=LocalSource(local=Path("../dev")),
        pinned=GitSource(git="../repository", version=1),
    )
    config.root.mkdir()
    with snapshots(config) as resolved:
        assert [item.alias for item in resolved] == ["head", "dev", "pinned"]
        head, dev, _ = resolved
        assert (head.root / "examples/personal").is_dir()
        assert dev.root.samefile(tmp_path / "dev")
        assert (dev.commit, head.release) == (None, None)
    assert (tmp_path / "dev").is_dir()


def test_deletes_snapshots_on_exit(repository: Repository, tmp_path: Path) -> None:
    with snapshots(
        project(tmp_path, all=GitSource(git=repository.url, version="head"))
    ) as (resolved,):
        assert resolved.root.is_dir()
    assert not resolved.root.parent.exists()


@pytest.mark.parametrize("error", [RuntimeError, KeyboardInterrupt])
def test_deletes_snapshots_after_interruption(
    repository: Repository, tmp_path: Path, error: type[BaseException]
) -> None:
    roots: list[Path] = []
    config = project(tmp_path, all=GitSource(git=repository.url, version="head"))
    with pytest.raises(error), snapshots(config) as (resolved,):
        roots.append(resolved.root)
        raise error
    assert roots and not roots[0].parent.exists()


def test_missing_suite_names_alias_path_and_revision(
    repository: Repository, tmp_path: Path
) -> None:
    commit = repository.git("rev-parse", "v1")
    config = project(
        tmp_path, personal=GitSource(git=repository.url, path="gone", version=1)
    )
    with pytest.raises(GitError) as caught, snapshots(config):
        pass
    assert str(caught.value) == f"personal: gone not found at {commit[:7]} (v1)"


def test_failed_fetch_names_alias(repository: Repository, tmp_path: Path) -> None:
    config = project(tmp_path, work=GitSource(git=repository.url, version=2))
    with pytest.raises(GitError, match="^work: git fetch failed"), snapshots(config):
        pass


def test_missing_local_directory(tmp_path: Path) -> None:
    config = project(tmp_path, dev=LocalSource(local=Path("gone")))
    message = "^dev: .*gone is not a directory"
    with pytest.raises(GitError, match=message), snapshots(config):
        pass
