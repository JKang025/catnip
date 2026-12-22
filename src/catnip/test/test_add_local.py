from pathlib import Path

import pytest
from typer.testing import CliRunner

from catnip.cli import app
from catnip.config import initialize, load_project
from catnip.models import LocalSource


def _run(*args: str) -> tuple[int, str]:
    result = CliRunner().invoke(app, args)
    return result.exit_code, result.output


def _succeed(*args: str) -> str:
    code, output = _run(*args)
    assert code == 0, output
    return output


def test_add_local_syncs_immediately_and_picks_up_uncommitted_edits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    suite = tmp_path / "live-suite"
    (suite / "instructions").mkdir(parents=True)
    instruction = suite / "instructions/guide.md"
    instruction.write_text("First draft.\n")

    project_root = tmp_path / "project"
    project_root.mkdir()
    initialize(project_root)
    monkeypatch.chdir(project_root)

    output = _succeed("add", "live", "../live-suite", "--local")
    assert output == "Added live from ../live-suite\n"
    assert load_project(project_root).config.sources["live"] == LocalSource(
        local=Path("../live-suite")
    )
    assert "First draft." in (project_root / "CLAUDE.md").read_text()
    assert "First draft." in (project_root / "AGENTS.md").read_text()

    # Edit the local suite directly (no Git repo or commit needed) and re-sync.
    instruction.write_text("Updated live draft.\n")
    _succeed("sync")
    assert "Updated live draft." in (project_root / "CLAUDE.md").read_text()
    assert "First draft." not in (project_root / "CLAUDE.md").read_text()


def test_add_local_rejects_missing_or_malformed_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()
    initialize(project_root)
    monkeypatch.chdir(project_root)
    config = project_root / ".catnip/config.toml"
    before = config.read_bytes()

    code, output = _run("add", "missing", "../nope", "--local")
    assert code == 1
    assert "is not a directory" in output
    assert config.read_bytes() == before

    bad_suite = tmp_path / "empty-dir"
    bad_suite.mkdir()
    code, output = _run("add", "empty", "../empty-dir", "--local")
    assert code == 1
    assert "expected an instructions/, rules/, or skills/ folder" in output
    assert config.read_bytes() == before


@pytest.mark.parametrize(
    "extra",
    [
        ["--path", "sub"],
        ["--branch", "main"],
        ["--tag", "v1"],
        ["--commit", "a" * 40],
    ],
)
def test_add_local_rejects_git_options(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, extra: list[str]
) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()
    initialize(project_root)
    monkeypatch.chdir(project_root)

    before = (project_root / ".catnip/config.toml").read_bytes()
    code, output = _run("add", "live", "../live", "--local", *extra)
    assert code == 2
    assert "cannot be combined" in output
    assert (project_root / ".catnip/config.toml").read_bytes() == before
