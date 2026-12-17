from pathlib import Path

import pytest

from catnip.git import GitError
from catnip.models import Branch, Commit, Selector, Tag
from catnip.refs import Resolved, resolve
from catnip.test.repository import Repository


def test_latest_branch_tag_and_commit(repository: Repository) -> None:
    main = repository.git("rev-parse", "HEAD")
    repository.git("checkout", "--quiet", "-b", "feature/x")
    branch = repository.commit("Work")
    repository.git("tag", "v2")
    repository.git("checkout", "--quiet", "main")
    url = repository.url
    assert resolve(url, "latest") == Resolved(ref="HEAD", commit=main)
    assert resolve(url, Branch("feature/x")).commit == branch
    assert resolve(url, Tag("v2")) == Resolved(ref="refs/tags/v2", commit=branch)
    assert resolve(url, Commit(main)) == Resolved(ref=main, commit=main)


def test_annotated_tag_resolves_to_its_commit(repository: Repository) -> None:
    commit = repository.git("rev-parse", "HEAD")
    repository.git("tag", "--annotate", "--message=Stable", "stable")
    assert repository.git("rev-parse", "stable") != commit
    assert resolve(repository.url, Tag("stable")).commit == commit


@pytest.mark.parametrize(
    ("selector", "message"),
    [(Branch("v1"), "branch v1 not found"), (Tag("main"), "tag main not found")],
)
def test_missing_ref(repository: Repository, selector: Selector, message: str) -> None:
    repository.git("tag", "v1")
    with pytest.raises(GitError, match=message):
        resolve(repository.url, selector)


def test_empty_repository(tmp_path: Path) -> None:
    (tmp_path / "empty").mkdir()
    empty = Repository(tmp_path / "empty")
    with pytest.raises(GitError, match="no commits on its default branch"):
        resolve(empty.url, "latest")


def test_lists_refs_once_per_url(repository: Repository) -> None:
    before = resolve(repository.url, "latest")
    repository.commit("Later")
    assert resolve(repository.url, "latest") == before
