"""Run Git against untrusted repositories without touching the user's clones."""

import os
import re
import subprocess
from collections.abc import Sequence
from pathlib import Path, PurePosixPath

from catnip.models import SECTIONS

TIMEOUT_SECONDS = 300
FULL_HASH = re.compile(r"[0-9a-f]{40}")

# Git sets these for hooks and aliases. They would redirect commands to another
# repository, such as the one whose hook started Catnip.
REPOSITORY_VARIABLES = {
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_COMMON_DIR",
    "GIT_DIR",
    "GIT_INDEX_FILE",
    "GIT_NAMESPACE",
    "GIT_OBJECT_DIRECTORY",
    "GIT_PREFIX",
    "GIT_SHALLOW_FILE",
    "GIT_WORK_TREE",
}

SETTINGS = {
    "core.autocrlf": "false",  # Keep bundled files byte for byte.
    "core.hooksPath": os.devnull,
    "core.symlinks": "false",
    "fetch.recurseSubmodules": "false",
    "maintenance.auto": "false",  # Avoid background work in a deleted directory.
    "submodule.recurse": "false",
}


class GitError(ValueError):
    """A Git failure suitable for CLI diagnostics."""


def run_git(*args: str, cwd: Path) -> str:
    """Run one Git command without prompts and return its output."""
    environment = {
        key: value
        for key, value in os.environ.items()
        if key not in REPOSITORY_VARIABLES
    }
    environment |= {"GIT_TERMINAL_PROMPT": "0", "GIT_LITERAL_PATHSPECS": "1"}
    options = [item for pair in SETTINGS.items() for item in ("-c", "=".join(pair))]
    try:
        result = subprocess.run(
            ["git", *options, *args],
            cwd=cwd,
            env=environment,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            errors="surrogateescape",
            timeout=TIMEOUT_SECONDS,
            check=False,
        )
    except FileNotFoundError as error:
        raise GitError("git is not installed or not on PATH") from error
    except subprocess.TimeoutExpired as error:
        raise GitError(
            f"git {args[0]} timed out after {TIMEOUT_SECONDS} seconds"
        ) from error
    if result.returncode != 0:
        detail = result.stderr.strip() or f"exit code {result.returncode}"
        raise GitError(f"git {args[0]} failed: {detail}")
    return result.stdout


def remote_url(root: Path, url: str) -> str:
    """Make a path to a local clone absolute, relative to the project root."""
    # Like Git, treat a colon before the first slash as a URL or an SSH host.
    return url if ":" in url.partition("/")[0] else str(root.absolute() / url)


def _fetch_commit(url: str, commit: str, into: Path) -> str:
    try:
        run_git("fetch", "--quiet", "--depth=1", "--", url, commit, cwd=into)
    except GitError:
        # Some servers only serve the tips of branches and tags.
        refs = ("+refs/heads/*:refs/remotes/source/*", "+refs/tags/*:refs/tags/*")
        run_git("fetch", "--quiet", "--", url, *refs, cwd=into)
    try:
        found = run_git("rev-parse", "--verify", f"{commit}^{{commit}}", cwd=into)
    except GitError as error:
        raise GitError(f"commit {commit} not found") from error
    if found.strip() != commit:
        raise GitError(f"{commit} is a tag object, not a commit")
    return commit


def _check_out(commit: str, path: str, into: Path) -> None:
    """Write one suite, or nothing if the commit does not contain it."""
    listing = run_git("ls-tree", "-r", "-z", commit, "--", path, cwd=into)
    entries = listing.split("\0")[:-1]
    for entry in entries:
        details, _, name = entry.partition("\t")
        # With core.symlinks off, a link becomes a regular file that load_suite
        # cannot recognize, so look for links in the commit itself.
        section = next(iter(PurePosixPath(name).relative_to(path).parts), None)
        if details.startswith("120000 ") and section in SECTIONS:
            raise GitError(f"{name}: symlinks not allowed")
    if entries:
        run_git("checkout", "--quiet", commit, "--", path, cwd=into)


def fetch_snapshot(url: str, ref: str, paths: Sequence[str], into: Path) -> str:
    """Fetch a ref or full commit hash, check out suite paths, return the commit.

    Skip paths that the commit does not contain, so the caller can report which
    source asked for them.
    """
    run_git("init", "--quiet", "--template=", cwd=into)
    if FULL_HASH.fullmatch(ref):
        commit = _fetch_commit(url, ref, into)
    else:
        run_git("fetch", "--quiet", "--depth=1", "--", url, ref, cwd=into)
        commit = run_git("rev-parse", "--verify", "FETCH_HEAD^{commit}", cwd=into)
    commit = commit.strip()
    for path in paths:
        _check_out(commit, path, into)
    return commit
