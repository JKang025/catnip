from pathlib import Path

import pytest
from typer.testing import CliRunner

from catnip.cli import app
from catnip.config import initialize, load_project
from catnip.models import Branch, Commit, GitSource, Tag
from catnip.test.repository import Repository

CONFIG = """# Defaults
agents = ['codex']  # Only Codex

# About personal
[sources.personal]
git = "URL"  # Shared
version = "latest"  # Not pinned
path = 'examples/personal'

# About work
[sources.work]
git = "URL"
path = "examples/work"
# No selector, so it follows latest

# About dev
[sources.dev]
local = "../dev"
"""


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "project"
    root.mkdir()
    initialize(root)
    monkeypatch.chdir(root)
    return root


@pytest.fixture
def path(root: Path, repository: Repository) -> Path:
    """A config with two suites, comments, and a local source."""
    dev = root.parent / "dev/instructions"
    dev.mkdir(parents=True)
    (dev / "dev.md").write_text("Dev notes.\n")
    path = root / ".catnip/config.toml"
    path.write_text(CONFIG.replace("URL", repository.url))
    return path


def run(*args: str) -> tuple[int, str]:
    result = CliRunner().invoke(app, args)
    return result.exit_code, result.output


def succeed(*args: str) -> str:
    code, output = run(*args)
    assert code == 0, output
    return output


def fail(path: Path, *args: str) -> str:
    """Return the error after checking that the command left the file alone."""
    before = path.read_bytes()
    code, output = run(*args)
    assert code == 1, output
    assert path.read_bytes() == before
    return output


def test_add_writes_first_source_with_defaults(
    root: Path, repository: Repository
) -> None:
    commit = repository.git("rev-parse", "--short=7", "HEAD")
    output = succeed("add", "personal", repository.url, "--path", "examples/personal")
    assert output == f"Added personal at latest ({commit})\n"
    assert (
        (root / ".catnip/config.toml").read_text()
        == f"""\
agents = ["codex", "claude", "gemini"]

[sources.personal]
git = "{repository.url}"
path = "examples/personal"
version = "latest"
instructions = ["**"]
rules = ["**"]
skills = ["**"]
"""
    )


def test_add_appends_and_preserves_text(path: Path, repository: Repository) -> None:
    extra = repository.root / "examples/extra/instructions"
    extra.mkdir(parents=True)
    (extra / "notes.md").write_text("Extra notes.\n")
    repository.commit("Add extra suite")
    before = path.read_text()
    succeed("add", "another", "../repository", "--path", "examples/extra")
    assert path.read_text().startswith(f"{before}\n[sources.another]\n")
    assert list(load_project(Path.cwd()).config.sources)[-1] == "another"


def test_add_root_suite(root: Path, repository: Repository) -> None:
    (repository.root / "instructions").mkdir()
    (repository.root / "instructions/a.md").write_text("Text")
    repository.commit("Add root suite")
    succeed("add", "all", repository.url)
    source = load_project(root).config.sources["all"]
    assert source == GitSource(git=repository.url)


@pytest.mark.parametrize(
    ("alias", "suite", "message"),
    [
        ("personal", "examples/personal", "already in use"),
        ("bad alias", "examples/personal", "Invalid source alias"),
        ("new", "../outside", "relative path"),
        ("new", "gone", "new: gone not found at"),
        ("new", "examples", "new: suite: expected an instructions/, rules/,"),
    ],
)
def test_failed_add(
    path: Path, repository: Repository, alias: str, suite: str, message: str
) -> None:
    assert message in fail(path, "add", alias, repository.url, "--path", suite)


def test_add_rejects_malformed_suite(path: Path, repository: Repository) -> None:
    (repository.root / "examples/work/instructions/notes.txt").write_text("Stray")
    repository.commit("Add stray file")
    output = fail(path, "add", "new", repository.url, "--path", "examples/work")
    assert "new: instructions/notes.txt: expected only .md files" in output


def test_use_replaces_selector_in_place(path: Path, repository: Repository) -> None:
    repository.git("branch", "dev")
    repository.git("tag", "v1")
    commit = repository.git("rev-parse", "HEAD")
    original = path.read_text()
    for args, line, selector in (
        (["--branch", "dev"], 'branch = "dev"', Branch("dev")),
        (["--tag", "v1"], 'tag = "v1"', Tag("v1")),
        (["--commit", commit], f'commit = "{commit}"', Commit(commit)),
        (["latest"], 'version = "latest"', "latest"),
    ):
        succeed("use", "personal", *args)
        assert path.read_text() == original.replace('version = "latest"', line)
        source = load_project(Path.cwd()).config.sources["personal"]
        assert isinstance(source, GitSource) and source.selector == selector


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["personal", "4"], "version: expected 'latest'"),
        (["personal", "--branch", "gone"], "personal: branch gone not found"),
        (["personal", "--tag", "gone"], "personal: tag gone not found"),
        (["personal", "--commit", "9f2c1ab"], "commit: expected a full hash"),
        (["personal", "--commit", "0" * 40], "not found"),
        (["dev", "latest"], "a local source has no versions"),
        (["gone", "latest"], "gone: no such source"),
    ],
)
def test_failed_use(path: Path, args: list[str], message: str) -> None:
    assert message in fail(path, "use", *args)


@pytest.mark.parametrize("args", [[], ["latest", "--branch", "main"]])
def test_use_requires_one_selector(path: Path, args: list[str]) -> None:
    before = path.read_bytes()
    code, _ = run("use", "personal", *args)
    assert code == 2
    assert path.read_bytes() == before


def test_remove_keeps_comments_about_other_sources(path: Path) -> None:
    before = path.read_text()
    start = before.index("[sources.personal]")
    end = before.index("# About work")
    succeed("remove", "personal")
    assert path.read_text() == before[:start] + before[end:]


def test_remove_every_source(path: Path) -> None:
    for alias in ("dev", "work", "personal"):
        succeed("remove", alias)
    assert "sources" not in path.read_text()
    assert "# About personal" in path.read_text()
    assert not load_project(Path.cwd()).config.sources


def test_remove_last_source_keeps_closing_comment(path: Path) -> None:
    path.write_text(path.read_text() + "\n# The end\n")
    succeed("remove", "dev")
    assert path.read_text().endswith("# The end\n")


def test_remove_unknown_alias(path: Path) -> None:
    assert "gone: no such source" in fail(path, "remove", "gone")


def test_missing_config_suggests_init(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    code, output = run("remove", "personal")
    assert code == 1
    assert "Run catnip init first" in output


def test_remove_keeps_comment_touching_the_next_header(
    path: Path, repository: Repository
) -> None:
    path.write_text(
        f'[sources.a]\ngit = "{repository.url}"\npath = "examples/personal"\n'
        f'# About b\n[sources.b]\ngit = "{repository.url}"  # Shared\n'
        'path = "examples/work"\n'
    )
    succeed("remove", "a")
    assert (
        path.read_text()
        == f'# About b\n[sources.b]\ngit = "{repository.url}"  # Shared\n'
        'path = "examples/work"\n'
    )


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ('sources.a.git = "a"\nsources.a.path = "b"\n', "rewrite dotted keys"),
        ('sources = { a = { git = "a" } }\n', "rewrite the inline table"),
    ],
)
def test_add_rejects_layouts_it_cannot_extend(
    path: Path, repository: Repository, text: str, message: str
) -> None:
    path.write_text(text)
    output = fail(path, "add", "b", repository.url, "--path", "examples/work")
    assert message in output


def test_add_rejects_two_selectors(path: Path, repository: Repository) -> None:
    before = path.read_bytes()
    code, _ = run("add", "new", repository.url, "--tag", "v1", "--branch", "main")
    assert code == 2
    assert path.read_bytes() == before


def test_add_selects_a_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, repository: Repository
) -> None:
    repository.git("tag", "v1")
    commit = repository.git("rev-parse", "HEAD")
    for alias, option, value, selector in (
        ("branch", "--branch", "main", Branch("main")),
        ("tag", "--tag", "v1", Tag("v1")),
        ("commit", "--commit", commit, Commit(commit)),
    ):
        project_root = tmp_path / f"project-{alias}"
        project_root.mkdir()
        initialize(project_root)
        monkeypatch.chdir(project_root)
        succeed("add", alias, repository.url, option, value, "--path", "examples/work")
        source = load_project(project_root).config.sources[alias]
        assert isinstance(source, GitSource) and source.selector == selector


def test_pin_one_alias_while_the_other_follows_latest(
    path: Path, repository: Repository
) -> None:
    before = path.read_text()
    commit = repository.git("rev-parse", "HEAD")
    assert succeed("pin", "personal") == f"personal is pinned to {commit}\n"
    pinned = before.replace('version = "latest"', f'commit = "{commit}"')
    assert path.read_text() == pinned
    personal, work, _ = load_project(Path.cwd()).config.sources.values()
    assert isinstance(personal, GitSource) and isinstance(work, GitSource)
    assert (personal.selector, work.selector) == (Commit(commit), "latest")
    succeed("pin", "personal")
    assert path.read_text() == pinned
    succeed("use", "personal", "latest")
    assert path.read_text() == before


def test_pin_adds_missing_selector_before_next_comment(
    path: Path, repository: Repository
) -> None:
    before = path.read_text()
    succeed("pin", "work")
    line = 'path = "examples/work"\n'
    commit = repository.git("rev-parse", "HEAD")
    assert path.read_text() == before.replace(line, f'{line}commit = "{commit}"\n')


def test_pin_keeps_the_commit_of_a_branch(path: Path, repository: Repository) -> None:
    repository.git("checkout", "--quiet", "-b", "dev")
    commit = repository.commit("Work")
    succeed("use", "personal", "--branch", "dev")
    assert succeed("pin", "personal") == f"personal is pinned to {commit}\n"


@pytest.mark.parametrize(
    ("alias", "message"),
    [("dev", "a local source has no versions"), ("gone", "gone: no such source")],
)
def test_failed_pin(path: Path, alias: str, message: str) -> None:
    assert message in fail(path, "pin", alias)
