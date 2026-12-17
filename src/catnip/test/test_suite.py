from pathlib import Path

import pytest

from catnip.models import Agent, Suite
from catnip.suite import SuiteError, load_suite

EXAMPLES = Path(__file__).resolve().parents[3] / "examples"


def write(root: Path, path: str, text: str = "Text") -> None:
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")


def write_skill(root: Path, folder: str, name: str) -> None:
    text = f"---\nname: {name}\ndescription: Check code.\n---\nBody\n"
    write(root, f"skills/{folder}/SKILL.md", text)


def test_personal_example() -> None:
    suite = load_suite(EXAMPLES / "personal")
    assert [item.path for item in suite.instructions] == ["general/comments.md"]
    assert [(item.path, item.paths) for item in suite.rules] == [
        ("languages/python.md", ("**/*.py",)),
        ("languages/rust.md", ("**/*.rs",)),
    ]
    assert suite.rules[0].body.startswith("Keep unit tests")
    (skill,) = suite.skills
    assert (skill.path, skill.name) == ("code-review", "code-review")
    assert skill.description == "Review a change for regressions and missing tests."
    assert skill.body.startswith("Read the changed behavior")


def test_work_example() -> None:
    suite = load_suite(EXAMPLES / "work")
    assert [item.path for item in suite.instructions] == ["conventions.md"]
    assert [item.name for item in suite.skills] == ["write-tests"]


def test_consumer_example_ignores_config() -> None:
    suite = load_suite(EXAMPLES / "consumer/.catnip")
    (instruction,) = suite.instructions
    assert instruction.agents == frozenset({Agent.CODEX, Agent.CLAUDE})
    assert instruction.body.startswith("Keep generated examples small")
    assert [item.name for item in suite.skills] == ["check-example"]


def test_nested_skill_keeps_folder_and_lists_resources(tmp_path: Path) -> None:
    write_skill(tmp_path, "python/lint", "lint-python")
    write(tmp_path, "skills/python/lint/scripts/run.sh")
    write(tmp_path, "skills/python/lint/notes.txt")
    write_skill(tmp_path, "python/lint-docs", "lint-docs")
    first, second = load_suite(tmp_path).skills
    assert (first.path, first.name) == ("python/lint", "lint-python")
    assert first.resources == ("notes.txt", "scripts/run.sh")
    assert (second.path, second.resources) == ("python/lint-docs", ())


def test_rule_targets_agents(tmp_path: Path) -> None:
    write(tmp_path, "rules/a.md", "---\npaths: [src/**]\nagents: [codex]\n---\nBody")
    (rule,) = load_suite(tmp_path).rules
    assert (rule.paths, rule.agents) == (("src/**",), frozenset({Agent.CODEX}))
    assert rule.body == "Body"


def test_ignores_files_that_macos_adds(tmp_path: Path) -> None:
    write_skill(tmp_path, "review", "review")
    for folder in ("instructions", "rules/languages", "skills", "skills/review"):
        write(tmp_path, f"{folder}/.DS_Store")
    suite = load_suite(tmp_path)
    assert (suite.instructions, suite.rules) == ((), ())
    assert suite.skills[0].resources == ()


@pytest.mark.parametrize("name", ["instructions", "rules", "skills"])
def test_empty_directory_is_a_valid_suite(tmp_path: Path, name: str) -> None:
    (tmp_path / name).mkdir()
    assert load_suite(tmp_path) == Suite()


def test_empty_suite(tmp_path: Path) -> None:
    with pytest.raises(SuiteError, match="instructions/, rules/, or skills/"):
        load_suite(tmp_path)


@pytest.mark.parametrize("name", ["instructions", "rules", "skills"])
def test_section_must_be_a_directory(tmp_path: Path, name: str) -> None:
    write(tmp_path, name)
    with pytest.raises(SuiteError, match=f"^{name}: expected a directory"):
        load_suite(tmp_path)


@pytest.mark.parametrize(
    ("text", "body"),
    [
        (b"No frontmatter\n---\n", "No frontmatter\n---\n"),
        (b"---\n---\nBody", "Body"),
        (b"---\nagents: all\n---\nBody\n---\nMore", "Body\n---\nMore"),
        (b"\xef\xbb\xbf---\r\nagents: all\r\n---\r\nBody", "Body"),
    ],
)
def test_split_frontmatter(tmp_path: Path, text: bytes, body: str) -> None:
    (tmp_path / "instructions").mkdir()
    (tmp_path / "instructions/a.md").write_bytes(text)
    (instruction,) = load_suite(tmp_path).instructions
    assert instruction.body == body


@pytest.mark.parametrize(
    ("path", "text", "message"),
    [
        ("instructions/a.md", "---\nagents: [\n---\n", "frontmatter: "),
        ("instructions/a.md", "---\nagents: all\n", "missing closing ---"),
        ("instructions/a.md", "---\n- item\n---\n", "frontmatter: expected a table"),
        ("instructions/a.md", "---\nagent: codex\n---\n", "unknown field"),
        ("instructions/nested/notes.txt", "", "expected only .md files"),
        ("instructions/a.md", "---\npaths: [a]\n---\n", "Move this file to rules/"),
        ("rules/a.md", "Body", "paths: expected a list of the files"),
        ("rules/a.md", "---\npaths: []\n---\n", "move it to instructions/"),
        ("rules/a.md", "---\npaths: a\n---\n", "paths: expected a list"),
        ("rules/a.md", "---\npaths: [1]\n---\n", "paths: expected a nonempty"),
        ("rules/a.md", "---\npaths: [../a]\n---\n", "paths: expected a relative"),
        ("rules/a.md", "---\npaths: [a]\npath: b\n---\n", "unknown field"),
        ("rules/nested/notes.txt", "", "expected only .md files under rules/"),
        ("skills/a/SKILL.md", "Body", "name: expected a nonempty string"),
        ("skills/a/SKILL.md", "---\nname: A b\n---\n", "name: expected 1 to 64"),
        ("skills/a/SKILL.md", "---\nname: a\n---\n", "description: expected"),
        ("skills/SKILL.md", "", "expected each skill in a folder"),
    ],
)
def test_errors_name_the_file(
    tmp_path: Path, path: str, text: str, message: str
) -> None:
    write(tmp_path, path, text)
    with pytest.raises(SuiteError) as caught:
        load_suite(tmp_path)
    assert str(caught.value).startswith(f"{path}: ")
    assert message in str(caught.value)


def test_invalid_utf8_names_the_file(tmp_path: Path) -> None:
    (tmp_path / "instructions").mkdir()
    (tmp_path / "instructions/a.md").write_bytes(b"\xff")
    with pytest.raises(SuiteError, match=r"^instructions/a\.md: .*utf-8"):
        load_suite(tmp_path)


def test_duplicate_name_reports_both_files(tmp_path: Path) -> None:
    write_skill(tmp_path, "go/lint", "lint")
    write_skill(tmp_path, "python/lint", "lint")
    with pytest.raises(SuiteError) as caught:
        load_suite(tmp_path)
    assert str(caught.value) == (
        "skills/python/lint/SKILL.md: name: 'lint' is already used by"
        " skills/go/lint/SKILL.md"
    )


def test_rejects_skill_inside_another_skill(tmp_path: Path) -> None:
    write_skill(tmp_path, "outer", "outer")
    write_skill(tmp_path, "outer/group/inner", "inner")
    with pytest.raises(SuiteError, match=r"^skills/outer/group/inner/SKILL\.md: "):
        load_suite(tmp_path)


@pytest.mark.parametrize("target", [".", "missing"])
@pytest.mark.parametrize(
    "link",
    ["instructions", "instructions/a.md", "rules/a/.DS_Store", "skills/review/a.txt"],
)
def test_rejects_symlinks(tmp_path: Path, link: str, target: str) -> None:
    root = tmp_path / "suite"
    write_skill(root, "review", "review")
    (root / link).parent.mkdir(parents=True, exist_ok=True)
    (root / link).symlink_to(tmp_path / target)
    with pytest.raises(SuiteError, match=f"^{link}: symlinks not allowed"):
        load_suite(root)
