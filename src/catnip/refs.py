"""Resolve version selectors against a remote repository's refs."""

from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from tempfile import gettempdir
from types import MappingProxyType
from typing import assert_never

from catnip.git import GitError, run_git
from catnip.models import Branch, Commit, Selector, Tag


@dataclass(frozen=True, kw_only=True)
class Resolved:
    ref: str
    commit: str


@cache
def _remote_refs(url: str) -> Mapping[str, str]:
    """List refs once per process, so every source sees the same state."""
    # Run outside the project so its Git settings cannot change the lookup.
    output = run_git("ls-remote", "--", url, cwd=Path(gettempdir()))
    refs: dict[str, str] = {}
    for line in output.splitlines():
        commit, _, name = line.partition("\t")
        # An annotated tag is followed by a peeled line with the tagged commit.
        refs[name.removesuffix("^{}")] = commit
    return MappingProxyType(refs)


def describe(selector: Selector) -> str:
    match selector:
        case "latest":
            return selector
        case Branch(name):
            return f"branch {name}"
        case Tag(name):
            return f"tag {name}"
        case Commit(sha):
            return f"commit {sha[:7]}"
        case _:
            assert_never(selector)


def resolve(url: str, selector: Selector) -> Resolved:
    """Find the ref to fetch and the commit it should produce.

    A commit hash resolves to itself. Only fetching it proves that it exists.
    """
    match selector:
        case "latest":
            ref = "HEAD"
        case Branch(name):
            ref = f"refs/heads/{name}"
        case Tag(name):
            ref = f"refs/tags/{name}"
        case Commit(sha):
            return Resolved(ref=sha, commit=sha)
        case _:
            assert_never(selector)
    commit = _remote_refs(url).get(ref)
    if commit is None:
        if selector == "latest":
            raise GitError("the repository has no commits on its default branch")
        raise GitError(f"{describe(selector)} not found")
    return Resolved(ref=ref, commit=commit)
