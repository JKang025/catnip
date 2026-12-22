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


def test_check_detects_missing_edited_and_upstream_drift(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, repository: Repository
) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()
    initialize(project_root)
    monkeypatch.chdir(project_root)

    _succeed("add", "personal", repository.url, "--path", "examples/personal")
    assert _succeed("check").strip() == "Up to date"

    # Manual edit causes check to fail without modifying files.
    claude_md = project_root / "CLAUDE.md"
    edited = claude_md.read_text() + "\nDrift!\n"
    claude_md.write_text(edited)
    code, output = _run("check")
    assert code == 1
    assert "~ CLAUDE.md" in output
    assert "Run catnip sync" in output
    assert claude_md.read_text() == edited

    # Sync fixes drift.
    _succeed("sync")
    assert _succeed("check").strip() == "Up to date"

    # Deleting a generated file is reported as an addition needed.
    claude_md.unlink()
    code, output = _run("check")
    assert code == 1
    assert "+ CLAUDE.md" in output
    _succeed("sync")

    # Upstream commit on latest is detected as drift.
    (repository.root / "examples/personal/instructions/general/comments.md").write_text(
        "New upstream instruction.\n"
    )
    repository.commit("Upstream change")
    refs._remote_refs.cache_clear()
    code, output = _run("check")
    assert code == 1
    assert "~ CLAUDE.md" in output


def test_clean_removes_edited_marked_outputs_and_preserves_user_inputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, repository: Repository
) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()
    initialize(project_root)
    monkeypatch.chdir(project_root)

    # Add project-local content under .catnip/
    local_instruction = project_root / ".catnip/instructions/local.md"
    local_instruction.write_text("Project-specific note.\n")

    _succeed("add", "personal", repository.url, "--path", "examples/personal")

    # Edit generated outputs by hand.
    claude_md = project_root / "CLAUDE.md"
    claude_md.write_text(claude_md.read_text() + "\nManual edit.\n")
    gen_rule = project_root / ".claude/rules/personal/languages/python.md"
    gen_rule.write_text(gen_rule.read_text() + "\nManual rule edit.\n")

    # Create unrelated handwritten files alongside generated ones.
    handwritten_rule = project_root / ".claude/rules/custom.md"
    handwritten_rule.write_text("# My custom rule\n")
    handwritten_skill = project_root / ".claude/skills/custom-skill/SKILL.md"
    handwritten_skill.parent.mkdir(parents=True)
    handwritten_skill.write_text(
        "---\nname: custom-skill\ndescription: Custom.\n---\nKeep me.\n"
    )

    output = _succeed("clean")
    assert "Removed " in output

    # All Catnip-marked outputs are gone, even though edited.
    assert not (project_root / "AGENTS.md").exists()
    assert not (project_root / "CLAUDE.md").exists()
    assert not (project_root / "GEMINI.md").exists()
    assert not (project_root / ".catnip/generated").exists()
    assert not (project_root / ".agents").exists()
    assert not (project_root / ".gemini").exists()
    assert not gen_rule.exists()
    assert not (project_root / ".claude/skills/code-review").exists()

    # User's .catnip/ inputs and unmarked files survive intact.
    assert (project_root / ".catnip/config.toml").exists()
    assert local_instruction.read_text() == "Project-specific note.\n"
    assert handwritten_rule.read_text() == "# My custom rule\n"
    assert handwritten_skill.exists()

    # Second clean reports nothing to clean.
    assert _succeed("clean").strip() == "Nothing to clean"
