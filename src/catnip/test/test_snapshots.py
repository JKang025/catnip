from pathlib import Path

import pytest

from catnip.git import GitError
from catnip.models import Branch, Commit, GitSource, LocalSource, Project, ProjectConfig
from catnip.releases import resolve
from catnip.snapshots import snapshots
from catnip.suite import load_suite
from catnip.test.repository import Repository


def project(root: Path, **sources: GitSource | LocalSource) -> Project:
    return Project(root=root, config=ProjectConfig(sources=sources))


def test_two_suites_share_one_fetch(repository: Repository, tmp_path: Path) -> None:
    config = project(
        tmp_path,
        personal=GitSource(git=repository.url, path="examples/personal"),
        work=GitSource(git=repository.url, path="./examples/work/"),
    )
    with snapshots(config) as (personal, work):
        assert (personal.alias, work.alias) == ("personal", "work")
        assert personal.root.parent == work.root.parent
        assert personal.commit == work.commit == repository.git("rev-parse", "HEAD")
        assert load_suite(personal.root).skills[0].name == "code-review"
        assert load_suite(work.root).skills[0].name == "write-tests"


def test_mixed_sources_keep_config_order(
    repository: Repository, tmp_path: Path
) -> None:
    (tmp_path / "dev").mkdir()
    config = project(
        tmp_path / "project",
        first=GitSource(git=repository.url),
        dev=LocalSource(local=Path("../dev")),
        last=GitSource(git="../repository"),
    )
    config.root.mkdir()
    with snapshots(config) as resolved:
        assert [item.alias for item in resolved] == ["first", "dev", "last"]
        first, dev, last = resolved
        assert (first.root / "examples/personal").is_dir()
        assert dev.root.samefile(tmp_path / "dev")
        assert dev.commit is None
        assert first.commit == last.commit
    assert (tmp_path / "dev").is_dir()


def test_deletes_snapshots_on_exit(repository: Repository, tmp_path: Path) -> None:
    with snapshots(project(tmp_path, all=GitSource(git=repository.url))) as (resolved,):
        assert resolved.root.is_dir()
    assert not resolved.root.parent.exists()


@pytest.mark.parametrize("error", [RuntimeError, KeyboardInterrupt])
def test_deletes_snapshots_after_interruption(
    repository: Repository, tmp_path: Path, error: type[BaseException]
) -> None:
    roots: list[Path] = []
    config = project(tmp_path, all=GitSource(git=repository.url))
    with pytest.raises(error), snapshots(config) as (resolved,):
        roots.append(resolved.root)
        raise error
    assert roots and not roots[0].parent.exists()


def test_missing_suite_names_alias_path_and_revision(
    repository: Repository, tmp_path: Path
) -> None:
    commit = repository.git("rev-parse", "HEAD")
    config = project(tmp_path, personal=GitSource(git=repository.url, path="gone"))
    with pytest.raises(GitError) as caught, snapshots(config):
        pass
    assert str(caught.value) == f"personal: gone not found at {commit[:7]} (latest)"


def test_failed_fetch_names_alias(tmp_path: Path) -> None:
    config = project(tmp_path, work=GitSource(git="missing"))
    with pytest.raises(GitError, match="^work: git fetch failed"), snapshots(config):
        pass


def test_missing_local_directory(tmp_path: Path) -> None:
    config = project(tmp_path, dev=LocalSource(local=Path("gone")))
    message = "^dev: .*gone is not a directory"
    with pytest.raises(GitError, match=message), snapshots(config):
        pass


def test_suites_from_different_commits(repository: Repository, tmp_path: Path) -> None:
    first = repository.git("rev-parse", "v1")
    repository.git("tag", "v9", "v1")
    added = repository.root / "examples/work/instructions/new.md"
    added.write_text("New")
    latest = repository.commit("Add instruction")
    repository.git("tag", "v10")
    config = project(
        tmp_path,
        personal=GitSource(git=repository.url, path="examples/personal", selector=9),
        work=GitSource(git=repository.url, path="examples/work"),
    )
    with snapshots(config) as (personal, work):
        assert (personal.commit, personal.release) == (first, 9)
        assert (work.commit, work.release) == (latest, 10)
        assert (work.root / "instructions/new.md").is_file()


def test_selectors_for_one_commit_share_one_fetch(
    repository: Repository, tmp_path: Path
) -> None:
    commit = repository.git("rev-parse", "HEAD")
    config = project(
        tmp_path,
        latest=GitSource(git=repository.url),
        branch=GitSource(git=repository.url, selector=Branch("main")),
        commit=GitSource(git=repository.url, selector=Commit(commit)),
    )
    with snapshots(config) as resolved:
        assert len({item.root for item in resolved}) == 1
        assert [item.release for item in resolved] == [1, None, None]


def test_reports_ref_that_moves_after_resolution(
    repository: Repository, tmp_path: Path
) -> None:
    resolve(repository.url, "head")
    repository.commit("Later")
    config = project(tmp_path, work=GitSource(git=repository.url, selector="head"))
    with pytest.raises(GitError, match="^work: HEAD moved"), snapshots(config):
        pass
