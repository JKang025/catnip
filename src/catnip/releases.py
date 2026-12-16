"""Resolve version selectors against a remote repository's refs."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from tempfile import gettempdir
from types import MappingProxyType
from typing import assert_never

from catnip.git import GitError, run_git
from catnip.models import Branch, Commit, Selector, Tag

RELEASE = re.compile(r"refs/tags/v([1-9][0-9]*)")


@dataclass(frozen=True, kw_only=True)
class Resolved:
    ref: str
    commit: str
    release: int | None = None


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


def list_releases(url: str) -> dict[int, str]:
    """Map each release number to its commit."""
    return {
        int(match[1]): commit
        for name, commit in _remote_refs(url).items()
        if (match := RELEASE.fullmatch(name))
    }


def describe(selector: Selector) -> str:
    match selector:
        case int():
            return f"v{selector}"
        case Branch(name):
            return f"branch {name}"
        case Tag(name):
            return f"tag {name}"
        case Commit(sha):
            return f"commit {sha}"
        case "latest" | "head":
            return selector
        case _:
            assert_never(selector)


def _resolve_release(url: str, number: int | None) -> Resolved:
    """Resolve a pinned release, or the highest one for None."""
    releases = list_releases(url)
    if not releases:
        raise GitError(
            "no release tags such as v1 found. Select head to follow the default branch"
        )
    number = max(releases) if number is None else number
    if number not in releases:
        available = ", ".join(f"v{item}" for item in sorted(releases, reverse=True))
        raise GitError(f"v{number} not found. Available releases: {available}")
    return Resolved(ref=f"refs/tags/v{number}", commit=releases[number], release=number)


def resolve(url: str, selector: Selector) -> Resolved:
    """Find the ref to fetch and the commit it should produce.

    A commit hash resolves to itself. Only fetching it proves that it exists.
    """
    match selector:
        case "latest":
            return _resolve_release(url, None)
        case int():
            return _resolve_release(url, selector)
        case Commit(sha):
            return Resolved(ref=sha, commit=sha)
        case "head":
            ref = "HEAD"
        case Branch(name):
            ref = f"refs/heads/{name}"
        case Tag(name):
            ref = f"refs/tags/{name}"
        case _:
            assert_never(selector)
    commit = _remote_refs(url).get(ref)
    if commit is None:
        raise GitError(f"{describe(selector)} not found")
    return Resolved(ref=ref, commit=commit)
