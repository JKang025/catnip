from pathlib import Path

import pytest
from typer.testing import CliRunner

from catnip.cli import app
from catnip.test.conftest import EXAMPLES


def _run(*args: str) -> tuple[int, str]:
    result = CliRunner().invoke(app, args)
    return result.exit_code, result.output


def test_validate_accepts_example_suites_without_consumer_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Run from a directory with no .catnip/config.toml.
    monkeypatch.chdir(tmp_path)
    for suite in (EXAMPLES / "personal", EXAMPLES / "work"):
        code, output = _run("validate", str(suite))
        assert code == 0, output
        assert f"Valid suite at {suite}" in output


def test_validate_defaults_to_current_directory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(EXAMPLES / "personal")
    code, output = _run("validate")
    assert code == 0, output
    assert "Valid suite at ." in output


def test_validate_reports_every_malformed_file_in_one_pass(tmp_path: Path) -> None:
    suite = tmp_path / "broken-suite"
    (suite / "instructions").mkdir(parents=True)
    (suite / "rules").mkdir(parents=True)
    (suite / "skills/alpha").mkdir(parents=True)
    (suite / "skills/beta").mkdir(parents=True)
    (suite / "skills/bad").mkdir(parents=True)

    # 1. Stray non-.md file under instructions/
    (suite / "instructions/notes.txt").write_text("Not markdown.\n")
    # 2. Instruction with paths frontmatter
    (suite / "instructions/misplaced.md").write_text(
        '---\npaths: ["**/*.py"]\n---\nBelongs in rules/.\n'
    )
    # 3. Rule without paths
    (suite / "rules/missing-paths.md").write_text("No paths here.\n")
    # 4. Symlink under rules/
    (suite / "rules/link.md").symlink_to(suite / "rules/missing-paths.md")
    # 5. Skill with invalid name
    (suite / "skills/bad/SKILL.md").write_text(
        "---\nname: Bad_Name\ndescription: Invalid.\n---\nBody.\n"
    )
    # 6. Duplicate skill name across two folders
    (suite / "skills/alpha/SKILL.md").write_text(
        "---\nname: dupe\ndescription: First.\n---\nOne.\n"
    )
    (suite / "skills/beta/SKILL.md").write_text(
        "---\nname: dupe\ndescription: Second.\n---\nTwo.\n"
    )

    code, output = _run("validate", str(suite))
    assert code == 1
    assert "instructions/misplaced.md: paths: instructions always load" in output
    assert (
        "instructions/notes.txt: expected only .md files under instructions/" in output
    )
    assert "rules/link.md: symlinks not allowed" in output
    assert "rules/missing-paths.md: paths: expected a list" in output
    assert "skills/bad/SKILL.md: name:" in output
    assert (
        "skills/beta/SKILL.md: name: 'dupe' is already used by skills/alpha/SKILL.md"
        in output
    )


def test_validate_rejects_missing_or_empty_directory(tmp_path: Path) -> None:
    code, output = _run("validate", str(tmp_path / "missing"))
    assert code == 1
    assert "expected a directory" in output

    empty = tmp_path / "empty"
    empty.mkdir()
    code, output = _run("validate", str(empty))
    assert code == 1
    assert "expected an instructions/, rules/, or skills/ folder" in output
