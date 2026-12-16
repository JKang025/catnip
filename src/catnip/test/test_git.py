from pathlib import Path

import pytest

from catnip.git import GitError, fetch_snapshot, remote_url, run_git
from catnip.test.repository import Repository

PATHS = ["examples/personal"]


@pytest.fixture
def into(tmp_path: Path) -> Path:
    directory = tmp_path / "into"
    directory.mkdir()
    return directory


@pytest.mark.parametrize("ref", ["HEAD", "refs/heads/dev", "refs/tags/v2"])
def test_fetch_by_name(repository: Repository, into: Path, ref: str) -> None:
    repository.git("checkout", "--quiet", "-b", "dev")
    (repository.root / "examples/personal/instructions/new.md").write_text("New")
    commit = repository.commit("Add instruction")
    repository.git("tag", "--annotate", "--message=Release", "v2")
    assert fetch_snapshot(repository.url, ref, PATHS, into) == commit
    assert (into / "examples/personal/instructions/new.md").read_text() == "New"
    assert not (into / "examples/work").exists()


def test_fetch_by_hash(repository: Repository, into: Path) -> None:
    first = repository.git("rev-parse", "HEAD")
    repository.commit("Later")
    assert fetch_snapshot(repository.url, first, PATHS, into) == first
    assert (into / "examples/personal").is_dir()
    assert run_git("rev-parse", "--is-shallow-repository", cwd=into) == "true\n"


def test_fetch_by_hash_when_the_server_refuses(
    repository: Repository, into: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repository.git("tag", "--delete", "v1")
    first = repository.git("rev-parse", "HEAD")
    repository.commit("Later")
    # Protocol 0 only serves hashes at the tip of a branch or tag.
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "protocol.version")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "0")
    assert fetch_snapshot(repository.url, first, PATHS, into) == first
    assert (into / "examples/personal").is_dir()
    assert run_git("rev-parse", "--is-shallow-repository", cwd=into) == "false\n"


def test_unknown_hash(repository: Repository, into: Path) -> None:
    with pytest.raises(GitError, match=f"commit {'0' * 40} not found"):
        fetch_snapshot(repository.url, "0" * 40, PATHS, into)


def test_tag_object_is_not_a_commit(repository: Repository, into: Path) -> None:
    repository.git("tag", "--annotate", "--message=Release", "v2")
    tag = repository.git("rev-parse", "v2")
    with pytest.raises(GitError, match="not a commit"):
        fetch_snapshot(repository.url, tag, PATHS, into)


def test_failure_includes_git_message(tmp_path: Path, into: Path) -> None:
    with pytest.raises(GitError, match=r"git fetch failed: .*missing"):
        fetch_snapshot((tmp_path / "missing").as_uri(), "HEAD", PATHS, into)


@pytest.mark.parametrize("path", ["instructions/link.md", "skills/code-review/key"])
@pytest.mark.parametrize("suite", [".", "examples/personal"])
def test_rejects_symlink_in_suite(
    repository: Repository, into: Path, path: str, suite: str
) -> None:
    link = repository.root / suite / path
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to("/etc/hosts")
    repository.commit("Add link")
    with pytest.raises(GitError, match=f"{path}: symlinks not allowed"):
        fetch_snapshot(repository.url, "HEAD", [suite], into)


def test_ignores_symlink_outside_suite_content(
    repository: Repository, into: Path
) -> None:
    (repository.root / "CLAUDE.md").symlink_to("AGENTS.md")
    (repository.root / "instructions").mkdir()
    (repository.root / "instructions/a.md").write_text("Text")
    repository.commit("Add link")
    fetch_snapshot(repository.url, "HEAD", ["."], into)
    assert (into / "instructions/a.md").is_file()
    assert not (into / "CLAUDE.md").is_symlink()


def test_ignores_hooks_and_repository_from_the_environment(
    repository: Repository,
    into: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    (hooks / "post-checkout").write_text(f"#!/bin/sh\ntouch {tmp_path}/ran\n")
    (hooks / "post-checkout").chmod(0o755)
    settings = tmp_path / "gitconfig"
    settings.write_text(f"[core]\n\thooksPath = {hooks}\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(settings))
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "elsewhere"))
    fetch_snapshot(repository.url, "HEAD", PATHS, into)
    assert (into / ".git").is_dir()
    assert not (tmp_path / "elsewhere").exists()
    assert not (tmp_path / "ran").exists()


@pytest.mark.parametrize(
    "url", ["https://example.com/a.git", "git@example.com:a/b.git", "file:///a"]
)
def test_remote_url_is_unchanged(url: str) -> None:
    assert remote_url(Path("/project"), url) == url


def test_path_to_clone_is_relative_to_project() -> None:
    assert remote_url(Path("/project"), "../agents") == "/project/../agents"
    assert remote_url(Path("/project"), "/agents") == "/agents"
