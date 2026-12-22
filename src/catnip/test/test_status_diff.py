from pathlib import Path

import pytest
from typer.testing import CliRunner

from catnip import refs
from catnip.cli import app
from catnip.config import initialize
from catnip.test.repository import Repository


def _run(*args: str) -> tuple[int, str]:
    result = CliRunner().invoke(app, args)
    return result.exit_code, result.output


def _succeed(*args: str) -> str:
    code, output = _run(*args)
    assert code == 0, output
    return output


def _tree(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def test_status_shows_selectors_and_freshly_resolved_commits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, repository: Repository
) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()
    initialize(project_root)
    monkeypatch.chdir(project_root)

    first_commit = repository.git("rev-parse", "HEAD")
    _succeed("add", "personal", repository.url, "--path", "examples/personal")
    _succeed("add", "work", repository.url, "--path", "examples/work")
    _succeed("pin", "work")

    # Advance upstream after pinning work.
    (repository.root / "examples/personal/instructions/general/comments.md").write_text(
        "Updated upstream guidance.\n"
    )
    second_commit = repository.commit("Update personal")
    refs._remote_refs.cache_clear()

    before = _tree(project_root)
    output = _succeed("status")
    assert _tree(project_root) == before
    assert "Agents: codex, claude, gemini" in output
    assert f"personal: latest -> {second_commit[:7]}" in output
    assert f"work: commit {first_commit[:7]}" in output


def test_status_reports_no_sources_and_local_sources(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()
    initialize(project_root)
    monkeypatch.chdir(project_root)

    assert "Sources: none" in _succeed("status")

    local_suite = tmp_path / "my-suite/instructions"
    local_suite.mkdir(parents=True)
    (local_suite / "a.md").write_text("Local rule.\n")
    (project_root / ".catnip/config.toml").write_text(
        'agents = ["claude"]\n\n[sources.dev]\nlocal = "../my-suite"\n'
    )
    output = _succeed("status")
    assert "Agents: claude" in output
    assert "dev: local (../my-suite)" in output


def test_diff_previews_add_modify_and_delete_without_changing_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, repository: Repository
) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()
    initialize(project_root)
    monkeypatch.chdir(project_root)

    # Write config directly without syncing first.
    (project_root / ".catnip/config.toml").write_text(
        f'agents = ["claude"]\n\n'
        f"[sources.personal]\n"
        f'git = "{repository.url}"\n'
        f'path = "examples/personal"\n'
        f'version = "latest"\n'
    )

    before = _tree(project_root)
    add_diff = _succeed("diff")
    assert _tree(project_root) == before
    assert "+++ b/CLAUDE.md" in add_diff
    assert "+Explain constraints" in add_diff

    # After syncing, diff reports up to date.
    _succeed("sync")
    assert _succeed("diff").strip() == "Up to date"

    # Edit a marked file and drop a rule from config to preview modify + delete.
    claude_md = project_root / "CLAUDE.md"
    claude_md.write_text(claude_md.read_text() + "\nLocal edit.\n")
    config = project_root / ".catnip/config.toml"
    config.write_text(config.read_text() + "rules = []\n")

    before_modify = _tree(project_root)
    change_diff = _succeed("diff")
    assert _tree(project_root) == before_modify
    assert "--- a/CLAUDE.md" in change_diff
    assert "-Local edit." in change_diff
    assert "--- a/.claude/rules/personal/languages/python.md" in change_diff
    assert "+++ /dev/null" in change_diff


def test_diff_handles_binary_bundled_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, repository: Repository
) -> None:
    skill = repository.root / "examples/personal/skills/code-review"
    (skill / "data.bin").write_bytes(b"\x00\xff")
    repository.commit("Add binary")

    project_root = tmp_path / "project"
    project_root.mkdir()
    initialize(project_root)
    monkeypatch.chdir(project_root)
    (project_root / ".catnip/config.toml").write_text(
        f'agents = ["claude"]\n\n'
        f"[sources.personal]\n"
        f'git = "{repository.url}"\n'
        f'path = "examples/personal"\n'
    )

    output = _succeed("diff")
    assert "Binary file .claude/skills/code-review/data.bin added" in output
