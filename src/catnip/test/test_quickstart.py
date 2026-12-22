from pathlib import Path

import pytest
from typer.testing import CliRunner

from catnip.cli import app
from catnip.test.repository import Repository


def _succeed(*args: str) -> str:
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 0, result.output
    return result.output


def test_documented_quickstart_runs_in_a_fresh_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, repository: Repository
) -> None:
    project_root = tmp_path / "fresh-project"
    project_root.mkdir()
    monkeypatch.chdir(project_root)

    # Validate the published example suites first.
    _succeed("validate", str(repository.root / "examples/personal"))
    _succeed("validate", str(repository.root / "examples/work"))

    # Run the documented quickstart flow against the example repository.
    _succeed("init")
    _succeed("add", "personal", repository.url, "--path", "examples/personal")
    _succeed("add", "work", repository.url, "--path", "examples/work")

    status = _succeed("status")
    assert "Agents: codex, claude, gemini" in status
    assert "personal: latest ->" in status
    assert "work: latest ->" in status

    assert _succeed("check").strip() == "Up to date"
    assert _succeed("diff").strip() == "Up to date"

    # Expected outputs exist for all three agents.
    for path in (
        "AGENTS.md",
        "CLAUDE.md",
        "GEMINI.md",
        ".catnip/generated/rules/personal/languages/python.md",
        ".catnip/generated/rules/personal/languages/rust.md",
        ".claude/rules/personal/languages/python.md",
        ".claude/rules/personal/languages/rust.md",
        ".agents/skills/code-review/SKILL.md",
        ".claude/skills/code-review/SKILL.md",
        ".gemini/skills/code-review/SKILL.md",
        ".agents/skills/write-tests/SKILL.md",
        ".claude/skills/write-tests/SKILL.md",
        ".gemini/skills/write-tests/SKILL.md",
    ):
        assert (project_root / path).is_file(), f"missing {path}"

    # Pin work, clean outputs, and re-sync cleanly from disk.
    _succeed("pin", "work")
    assert "work: commit " in _succeed("status")

    _succeed("clean")
    assert not (project_root / "CLAUDE.md").exists()
    assert (project_root / ".catnip/config.toml").exists()

    _succeed("sync")
    assert _succeed("check").strip() == "Up to date"
