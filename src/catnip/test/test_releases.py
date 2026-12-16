import pytest

from catnip.git import GitError
from catnip.models import Branch, Commit, Selector, Tag
from catnip.releases import Resolved, list_releases, resolve
from catnip.test.repository import Repository


def test_releases_compare_numerically_and_ignore_other_tags(
    repository: Repository,
) -> None:
    first = repository.git("rev-parse", "HEAD")
    repository.git("tag", "v9")
    second = repository.commit("Second")
    repository.git("tag", "v10")
    repository.commit("Third")
    for tag in ("v0.1.0", "v01", "v0", "v11-beta", "nested/v12", "V13"):
        repository.git("tag", tag)
    assert list_releases(repository.url) == {1: first, 9: first, 10: second}
    assert resolve(repository.url, "latest") == Resolved(
        ref="refs/tags/v10", commit=second, release=10
    )
    assert resolve(repository.url, 9).commit == first


@pytest.mark.parametrize("selector", [2, "latest", Tag("v2")])
def test_annotated_tag_resolves_to_its_commit(
    repository: Repository, selector: Selector
) -> None:
    commit = repository.commit("Second")
    repository.git("tag", "--annotate", "--message=Release", "v2")
    assert repository.git("rev-parse", "v2") != commit
    assert resolve(repository.url, selector).commit == commit


def test_branch_tag_head_and_commit(repository: Repository) -> None:
    main = repository.git("rev-parse", "HEAD")
    repository.git("checkout", "--quiet", "-b", "feature/x")
    branch = repository.commit("Work")
    repository.git("tag", "v0.1.0")
    repository.git("checkout", "--quiet", "main")
    url = repository.url
    assert resolve(url, "head") == Resolved(ref="HEAD", commit=main)
    assert resolve(url, Branch("feature/x")).commit == branch
    assert resolve(url, Tag("v0.1.0")) == Resolved(
        ref="refs/tags/v0.1.0", commit=branch
    )
    assert resolve(url, Commit(main)) == Resolved(ref=main, commit=main)


def test_missing_release_lists_available(repository: Repository) -> None:
    repository.git("tag", "v10")
    with pytest.raises(GitError, match=r"v3 not found\. Available releases: v10, v1$"):
        resolve(repository.url, 3)


@pytest.mark.parametrize("selector", ["latest", 1])
def test_no_releases_suggests_head(repository: Repository, selector: Selector) -> None:
    repository.git("tag", "--delete", "v1")
    with pytest.raises(GitError, match="Select head"):
        resolve(repository.url, selector)


@pytest.mark.parametrize(
    ("selector", "message"),
    [(Branch("v1"), "branch v1 not found"), (Tag("main"), "tag main not found")],
)
def test_missing_ref(repository: Repository, selector: Selector, message: str) -> None:
    with pytest.raises(GitError, match=message):
        resolve(repository.url, selector)


def test_lists_refs_once_per_url(repository: Repository) -> None:
    before = resolve(repository.url, "head")
    repository.commit("Later")
    assert resolve(repository.url, "head") == before
