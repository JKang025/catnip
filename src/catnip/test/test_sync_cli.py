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


def test_use_matches_manual_edit_plus_sync_offline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, repository: Repository
) -> None:
    # Create a dev branch with updated personal instructions and rules.
    repository.git("checkout", "--quiet", "-b", "dev")
    (repository.root / "examples/personal/instructions/general/comments.md").write_text(
        "Prefer clear names over comments on dev.\n"
    )
    repository.commit("Update personal instructions on dev")
    repository.git("checkout", "--quiet", "main")

    project_cli = tmp_path / "via-cli"
    project_manual = tmp_path / "via-manual"
    for project_root in (project_cli, project_manual):
        project_root.mkdir()
        initialize(project_root)
        monkeypatch.chdir(project_root)
        _succeed("add", "personal", repository.url, "--path", "examples/personal")
        _succeed("add", "work", repository.url, "--path", "examples/work")

    # Project A switches to branch dev via `catnip use`.
    monkeypatch.chdir(project_cli)
    _succeed("use", "personal", "--branch", "dev")

    # Project B edits .catnip/config.toml manually and runs `catnip sync`.
    monkeypatch.chdir(project_manual)
    config = project_manual / ".catnip/config.toml"
    config.write_text(
        config.read_text().replace('version = "latest"', 'branch = "dev"', 1)
    )
    output = _succeed("sync")
    assert output.startswith("Synced (wrote ")

    # Both projects produce byte-for-byte identical configs and generated outputs.
    assert _tree(project_cli) == _tree(project_manual)
    assert (
        "Prefer clear names over comments on dev."
        in (project_cli / "CLAUDE.md").read_text()
    )

    # Running `catnip sync` again is repeatable and changes nothing.
    before = _tree(project_cli)
    monkeypatch.chdir(project_cli)
    _succeed("sync")
    assert _tree(project_cli) == before


def test_source_commands_update_and_clean_generated_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, repository: Repository
) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()
    initialize(project_root)
    monkeypatch.chdir(project_root)

    _succeed("add", "personal", repository.url, "--path", "examples/personal")
    assert (project_root / "AGENTS.md").exists()
    assert (project_root / "CLAUDE.md").exists()
    assert (project_root / "GEMINI.md").exists()
    assert (project_root / ".claude/skills/code-review/SKILL.md").exists()

    # Pin personal, then advance upstream and verify sync keeps the pinned content.
    _succeed("pin", "personal")
    (repository.root / "examples/personal/instructions/general/comments.md").write_text(
        "New upstream text.\n"
    )
    repository.commit("Advance personal")
    refs._remote_refs.cache_clear()

    _succeed("sync")
    assert "New upstream text." not in (project_root / "CLAUDE.md").read_text()

    # Unpinning with `use personal latest` immediately syncs the newer commit.
    _succeed("use", "personal", "latest")
    assert "New upstream text." in (project_root / "CLAUDE.md").read_text()

    # Removing the only source removes all stale generated files.
    _succeed("remove", "personal")
    assert not (project_root / "AGENTS.md").exists()
    assert not (project_root / "CLAUDE.md").exists()
    assert not (project_root / "GEMINI.md").exists()
    assert not (project_root / ".claude").exists()
    assert not (project_root / ".agents").exists()
    assert not (project_root / ".gemini").exists()


def test_recovery_after_failed_compilation_on_source_edit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, repository: Repository
) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()
    initialize(project_root)
    monkeypatch.chdir(project_root)

    _succeed("add", "work", repository.url, "--path", "examples/work")
    previous_claude = (project_root / "CLAUDE.md").read_bytes()
    previous_skill = (project_root / ".claude/skills/write-tests/SKILL.md").read_bytes()

    # Adding a second source with a duplicate skill name saves config, fails sync,
    # and leaves previous generated outputs untouched.
    code, output = _run("add", "work2", repository.url, "--path", "examples/work")
    assert code == 1
    assert "Saved .catnip/config.toml, but cannot sync:" in output
    assert "more than one skill is named 'write-tests'" in output
    assert "Fix the issue and run catnip sync" in output

    config = project_root / ".catnip/config.toml"
    assert "[sources.work2]" in config.read_text()
    assert (project_root / "CLAUDE.md").read_bytes() == previous_claude
    assert (
        project_root / ".claude/skills/write-tests/SKILL.md"
    ).read_bytes() == previous_skill

    # Exclude the duplicate skill in config.toml and recover with `catnip sync`.
    config.write_text(config.read_text() + 'exclude_skills = ["write-tests"]\n')
    _succeed("sync")
    assert (project_root / "CLAUDE.md").read_text().count(
        "Include a summary and a reproducible test plan"
    ) == 2


def test_recovery_after_unmarked_file_collision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, repository: Repository
) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()
    initialize(project_root)
    monkeypatch.chdir(project_root)

    handwritten = project_root / "CLAUDE.md"
    handwritten.write_text("# Handwritten notes\n")

    code, output = _run("add", "work", repository.url, "--path", "examples/work")
    assert code == 1
    assert "Saved .catnip/config.toml, but cannot sync:" in output
    assert "CLAUDE.md: unmarked file" in output
    assert handwritten.read_text() == "# Handwritten notes\n"
    assert not (project_root / "AGENTS.md").exists()

    handwritten.unlink()
    _succeed("sync")
    assert (project_root / "AGENTS.md").exists()
    assert (project_root / "CLAUDE.md").exists()
