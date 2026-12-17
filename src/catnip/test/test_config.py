from pathlib import Path

import pytest
from typer.testing import CliRunner

from catnip.cli import app
from catnip.config import ConfigError, edit_config, initialize, load_project
from catnip.models import GitSource, ProjectConfig


def test_init_creates_default_consumer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(app, ["init"])
    assert result.exit_code == 0
    assert load_project(tmp_path).config == ProjectConfig()
    for name in ("instructions", "rules", "skills"):
        assert (tmp_path / ".catnip" / name).is_dir()


def test_repeat_init_preserves_input_and_repairs_missing_directory(
    tmp_path: Path,
) -> None:
    path = initialize(tmp_path)
    existing = '# Custom targets\nagents = ["gemini"]\n'
    path.write_text(existing)
    note = path.parent / "instructions/project.md"
    note.write_text("Project rules")
    for name in ("rules", "skills"):
        (path.parent / name).rmdir()
    initialize(tmp_path)
    assert path.read_text() == existing
    assert note.read_text() == "Project rules"
    for name in ("rules", "skills"):
        assert (path.parent / name).is_dir()


def test_edit_preserves_other_toml(tmp_path: Path) -> None:
    path = initialize(tmp_path)
    original = """# Defaults
agents = ['codex']

[sources.personal]
git = "https://example.com/suites.git"
path = "personal"  # Keep this
"""
    path.write_text(original)
    with edit_config(tmp_path) as doc:
        doc["sources"]["personal"]["path"] = "work"
    assert path.read_text() == original.replace('"personal"', '"work"')
    source = load_project(tmp_path).config.sources["personal"]
    assert isinstance(source, GitSource) and source.path == "work"


def test_invalid_edit_does_not_write(tmp_path: Path) -> None:
    path = initialize(tmp_path)
    before = path.read_bytes()
    with pytest.raises(ConfigError), edit_config(tmp_path) as doc:
        doc["agents"] = ["unknown"]
    assert path.read_bytes() == before


@pytest.mark.parametrize("bad", ["agents = [", 'agents = ["unknown"]'])
def test_invalid_existing_file_reports_path_without_overwriting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bad: str
) -> None:
    monkeypatch.chdir(tmp_path)
    path = initialize(tmp_path)
    path.write_text(bad)
    result = CliRunner().invoke(app, ["init"])
    assert result.exit_code == 1
    assert "config.toml" in result.output
    assert path.read_text() == bad


def test_init_rejects_symlink_to_another_directory(tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (tmp_path / ".catnip").symlink_to(elsewhere)
    with pytest.raises(ConfigError):
        initialize(tmp_path)
    assert not list(elsewhere.iterdir())
