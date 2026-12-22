import stat
from pathlib import Path

import pytest

from catnip.agents import MARKER
from catnip.config import load_project
from catnip.models import Artifact, Project
from catnip.sync import SyncError, apply_plan, is_marked, sync_from_disk, sync_project
from catnip.test.repository import Repository


def _snapshot(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file() and not path.is_symlink()
    }


@pytest.fixture
def project(repository: Repository) -> Project:
    skill = repository.root / "examples/personal/skills/code-review"
    (skill / "scripts").mkdir()
    (skill / "scripts/run.sh").write_bytes(b"#!/bin/sh\necho ok\n")
    (skill / "scripts/run.sh").chmod(0o755)
    repository.commit("Add bundled script")

    root = repository.root / "examples/consumer"
    config = root / ".catnip/config.toml"
    url = "https://github.com/JKang025/catnip.git"
    config.write_text(config.read_text().replace(url, repository.url))
    return load_project(root)


def test_is_marked_checks_header_not_arbitrary_body_text(tmp_path: Path) -> None:
    plain = tmp_path / "plain.md"
    plain.write_text(f"{MARKER}\n\nHello.\n")
    assert is_marked(plain)

    with_frontmatter = tmp_path / "skill.md"
    with_frontmatter.write_text(f"---\nname: a\n---\n{MARKER}\n\nBody.\n")
    assert is_marked(with_frontmatter)

    quoted = tmp_path / "handwritten.md"
    quoted.write_text(f"# Notes\n\nCatnip uses:\n```\n{MARKER}\n```\n")
    assert not is_marked(quoted)

    link = tmp_path / "link.md"
    link.symlink_to(plain)
    assert not is_marked(link)


def test_syncs_example_project_and_preserves_executable_bit(project: Project) -> None:
    result = sync_project(project)
    assert result.removed == ()
    assert "AGENTS.md" in result.written
    assert "CLAUDE.md" in result.written
    assert "GEMINI.md" in result.written
    assert ".claude/rules/personal/languages/python.md" in result.written
    assert ".catnip/generated/rules/personal/languages/python.md" in result.written

    script = project.root / ".claude/skills/code-review/scripts/run.sh"
    assert script.read_bytes() == b"#!/bin/sh\necho ok\n"
    assert bool(script.stat().st_mode & stat.S_IXUSR)

    # Sync is repeatable with identical outputs.
    first = _snapshot(project.root)
    second_result = sync_project(project)
    assert second_result.written == result.written
    assert second_result.removed == ()
    assert _snapshot(project.root) == first


def test_overwrites_edited_marked_outputs_and_drops_stale_bundled_files(
    project: Project,
) -> None:
    sync_project(project)
    claude_md = project.root / "CLAUDE.md"
    original_claude = claude_md.read_text()
    claude_md.write_text(original_claude + "\nManual edit.\n")

    extra_in_skill = project.root / ".claude/skills/code-review/stale.txt"
    extra_in_skill.write_text("leftover")

    sync_project(project)
    assert claude_md.read_text() == original_claude
    assert not extra_in_skill.exists()


def test_removes_stale_marked_outputs_and_keeps_unmarked_files(
    project: Project,
) -> None:
    sync_project(project)

    # Create unrelated handwritten files in the same directories.
    handwritten_rule = project.root / ".claude/rules/handwritten.md"
    handwritten_rule.write_text("# My own rule\n")
    handwritten_skill = project.root / ".claude/skills/my-skill/SKILL.md"
    handwritten_skill.parent.mkdir(parents=True)
    handwritten_skill.write_text("---\nname: my-skill\ndescription: Mine.\n---\nHi.\n")

    # Disable gemini and drop work source from config.
    config = project.root / ".catnip/config.toml"
    text = config.read_text()
    text = text.replace('agents = ["codex", "claude", "gemini"]', 'agents = ["claude"]')
    text = text.replace('skills = ["**"]', 'skills = ["code-review"]', 1)
    config.write_text(text)

    result = sync_from_disk(project.root)
    assert not (project.root / "AGENTS.md").exists()
    assert not (project.root / "GEMINI.md").exists()
    assert not (project.root / ".catnip/generated").exists()
    assert not (project.root / ".agents").exists()
    assert not (project.root / ".gemini").exists()
    assert "AGENTS.md" in result.removed
    assert "GEMINI.md" in result.removed
    assert ".catnip/generated/rules/personal/languages/python.md" in result.removed
    assert ".agents/skills/code-review" in result.removed
    assert ".gemini/skills/code-review" in result.removed

    # Unmarked handwritten files survive untouched.
    assert handwritten_rule.read_text() == "# My own rule\n"
    assert handwritten_skill.exists()


@pytest.mark.parametrize(
    ("setup_path", "content", "expected"),
    [
        ("CLAUDE.md", "# Handwritten\n", "CLAUDE.md: unmarked file"),
        (
            ".claude/rules/personal/languages/python.md",
            "# Handwritten rule\n",
            ".claude/rules/personal/languages/python.md: unmarked file",
        ),
        (
            ".claude/skills/code-review/SKILL.md",
            "---\nname: code-review\ndescription: Mine.\n---\nBody.\n",
            ".claude/skills/code-review: unmarked skill",
        ),
    ],
)
def test_rejects_unmarked_collisions_without_writing_anything(
    project: Project, setup_path: str, content: str, expected: str
) -> None:
    target = project.root / setup_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content)
    before = _snapshot(project.root)

    with pytest.raises(SyncError, match=expected):
        sync_project(project)

    assert _snapshot(project.root) == before


def test_rejects_directory_at_file_destination_and_file_at_skill_dir(
    tmp_path: Path,
) -> None:
    (tmp_path / "AGENTS.md").mkdir()
    with pytest.raises(SyncError, match="directory occupies generated file"):
        apply_plan(
            tmp_path,
            [Artifact(destination="AGENTS.md", content=b"x", origins=("a",))],
        )

    (tmp_path / ".claude/skills").mkdir(parents=True)
    (tmp_path / ".claude/skills/review").write_text("not a dir")
    with pytest.raises(SyncError, match="unmarked file occupies directory path"):
        apply_plan(
            tmp_path,
            [
                Artifact(
                    destination=".claude/skills/review/SKILL.md",
                    content=b"x",
                    origins=("a",),
                )
            ],
        )


def test_rejects_symlink_traversal_on_file_and_parent_directories(
    tmp_path: Path,
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    secret = outside / "secret.md"
    secret.write_text(f"{MARKER}\n\nDo not overwrite.\n")

    project_root = tmp_path / "project"
    project_root.mkdir()

    # Symlink directly at target file.
    (project_root / "AGENTS.md").symlink_to(secret)
    with pytest.raises(SyncError, match="refusing to write through symlink"):
        apply_plan(
            project_root,
            [
                Artifact(
                    destination="AGENTS.md",
                    content=f"{MARKER}\n\nNew.\n".encode(),
                    origins=("a",),
                )
            ],
        )
    assert secret.read_text() == f"{MARKER}\n\nDo not overwrite.\n"
    (project_root / "AGENTS.md").unlink()

    # Symlink at parent directory.
    (project_root / ".claude").symlink_to(outside)
    with pytest.raises(SyncError, match="refusing to write through symlink"):
        apply_plan(
            project_root,
            [
                Artifact(
                    destination=".claude/rules/a/r.md",
                    content=f"{MARKER}\n\nRule.\n".encode(),
                    origins=("a",),
                )
            ],
        )
    assert not (outside / "rules").exists()


def test_rejects_symlink_inside_marked_skill_directory(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    project_root = tmp_path / "project"
    skill_dir = project_root / ".claude/skills/review"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(f"---\nname: review\n---\n{MARKER}\n\nOk.\n")
    (skill_dir / "scripts").symlink_to(outside)

    with pytest.raises(SyncError, match="refusing to write through symlink"):
        apply_plan(
            project_root,
            [
                Artifact(
                    destination=".claude/skills/review/SKILL.md",
                    content=f"---\nname: review\n---\n{MARKER}\n\nOk.\n".encode(),
                    origins=("a",),
                ),
                Artifact(
                    destination=".claude/skills/review/scripts/run.sh",
                    content=b"#!/bin/sh\n",
                    origins=("a",),
                    executable=True,
                ),
            ],
        )
    assert not (outside / "run.sh").exists()
