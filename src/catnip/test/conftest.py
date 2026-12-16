import os
import shutil
from pathlib import Path

import pytest

from catnip.test.repository import Repository

EXAMPLES = Path(__file__).resolve().parents[3] / "examples"


@pytest.fixture(autouse=True)
def isolated_git(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the developer's Git settings, such as commit signing, out of tests."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "Test")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "test@example.com")


@pytest.fixture
def repository(tmp_path: Path) -> Repository:
    """Serve the example suites over file://, with the first commit tagged v1."""
    root = tmp_path / "repository"
    shutil.copytree(EXAMPLES, root / "examples")
    repository = Repository(root)
    repository.commit("Add examples")
    repository.git("tag", "v1")
    return repository
