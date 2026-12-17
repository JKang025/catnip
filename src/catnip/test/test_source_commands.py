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
version = 1  # Keep pinned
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
    """A config with two pinned suites, comments, and a local source."""
    path = root / ".catnip/config.toml"
    path.write_text(CONFIG.replace("URL", repository.url))
    return path


def run(*args: str, answer: str = "") -> tuple[int, str]:
    result = CliRunner().invoke(app, args, input=answer)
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
    commit = repository.git("rev-parse", "--short=7", "v1")
    output = succeed("add", "personal", repository.url, "--path", "examples/personal")
    assert output == f"Added personal at v1 ({commit})\n"
    assert (
        (root / ".catnip/config.toml").read_text()
        == f"""\
agents = ["codex", "claude", "gemini"]

[sources.personal]
git = "{repository.url}"
path = "examples/personal"
version = "latest"
instructions = ["**"]
skills = ["*"]
"""
    )


def test_add_appends_and_preserves_text(path: Path, repository: Repository) -> None:
    before = path.read_text()
    succeed("add", "another", "../repository", "--path", "examples/work")
    assert path.read_text().startswith(f"{before}\n[sources.another]\n")
    assert list(load_project(Path.cwd()).config.sources)[-1] == "another"


def test_add_root_suite(root: Path, repository: Repository) -> None:
    (repository.root / "instructions").mkdir()
    (repository.root / "instructions/a.md").write_text("Text")
    repository.commit("Add root suite")
    repository.git("tag", "v2")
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
        ("new", "examples", "new: suite: expected an instructions/ or skills/"),
    ],
)
def test_failed_add(
    path: Path, repository: Repository, alias: str, suite: str, message: str
) -> None:
    assert message in fail(path, "add", alias, repository.url, "--path", suite)


def test_add_rejects_malformed_suite(path: Path, repository: Repository) -> None:
    (repository.root / "examples/work/instructions/notes.txt").write_text("Stray")
    repository.commit("Add stray file")
    repository.git("tag", "v2")
    output = fail(path, "add", "new", repository.url, "--path", "examples/work")
    assert "new: instructions/notes.txt: expected only .md files" in output


def test_pin_one_alias_while_the_other_tracks_latest(
    path: Path, repository: Repository
) -> None:
    repository.commit("Second")
    repository.git("tag", "v2")
    succeed("use", "work", "latest")
    before = path.read_text()
    succeed("use", "personal", "2")
    assert path.read_text() == before.replace("version = 1 ", "version = 2 ")
    personal, work, _ = load_project(Path.cwd()).config.sources.values()
    assert isinstance(personal, GitSource) and isinstance(work, GitSource)
    assert (personal.selector, work.selector) == (2, "latest")


def test_use_replaces_selector_in_place(path: Path, repository: Repository) -> None:
    repository.git("branch", "dev")
    commit = repository.git("rev-parse", "HEAD")
    original = path.read_text()
    for args, line, selector in (
        (["--branch", "dev"], 'branch = "dev"', Branch("dev")),
        (["--tag", "v1"], 'tag = "v1"', Tag("v1")),
        (["--commit", commit], f'commit = "{commit}"', Commit(commit)),
        (["head"], 'version = "head"', "head"),
        (["1"], "version = 1", 1),
    ):
        succeed("use", "personal", *args)
        assert path.read_text() == original.replace("version = 1", line)
        source = load_project(Path.cwd()).config.sources["personal"]
        assert isinstance(source, GitSource) and source.selector == selector


def test_use_adds_missing_selector_before_next_comment(path: Path) -> None:
    before = path.read_text()
    succeed("use", "work", "head")
    line = 'path = "examples/work"\n'
    assert path.read_text() == before.replace(line, f'{line}version = "head"\n')


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["personal", "7"], "personal: v7 not found. Available releases: v1"),
        (["personal", "0"], "version: expected a positive integer"),
        (["personal", "v1"], "version: expected a positive integer"),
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


@pytest.mark.parametrize("args", [[], ["1", "--branch", "main"]])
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


def test_versions_marks_selection(path: Path, repository: Repository) -> None:
    first = repository.git("rev-parse", "v1")
    second = repository.commit("Second")
    repository.git("tag", "v10")
    head = repository.commit("Third")
    assert succeed("versions", "personal") == (
        f"  v10   {second}\n* v1    {first}\n  head  {head}\n"
    )
    assert succeed("versions", "work") == (
        f"* v10   {second} (latest)\n  v1    {first}\n  head  {head}\n"
    )


def test_versions_shows_other_selections(path: Path, repository: Repository) -> None:
    first = repository.git("rev-parse", "v1")
    succeed("use", "personal", "--branch", "main")
    assert succeed("versions", "personal").endswith(f"* branch main  {first}\n")
    succeed("use", "personal", "--commit", first)
    assert succeed("versions", "personal").endswith(f"* commit  {first}\n")
    path.write_text(path.read_text().replace(f'commit = "{first}"', "version = 5"))
    assert succeed("versions", "personal").endswith("* v5    not found\n")


def test_versions_rejects_local_source(path: Path) -> None:
    assert "a local source has no versions" in fail(path, "versions", "dev")


def test_missing_config_suggests_init(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    code, output = run("remove", "personal")
    assert code == 1
    assert "Run catnip init first" in output


def test_remove_keeps_comment_touching_the_next_header(path: Path) -> None:
    path.write_text(
        '[sources.a]\ngit = "a"\n# About b\n[sources.b]\ngit = "b"  # Shared\n'
    )
    succeed("remove", "a")
    assert path.read_text() == '# About b\n[sources.b]\ngit = "b"  # Shared\n'


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ('sources.a.git = "a"\nsources.a.version = 1\n', "rewrite dotted keys"),
        ('sources = { a = { git = "a" } }\n', "rewrite the inline table"),
    ],
)
def test_add_rejects_layouts_it_cannot_extend(
    path: Path, repository: Repository, text: str, message: str
) -> None:
    path.write_text(text)
    output = fail(path, "add", "b", repository.url, "--path", "examples/work")
    assert message in output


def test_add_selects_a_version(root: Path, repository: Repository) -> None:
    commit = repository.git("rev-parse", "HEAD")
    for alias, args, selector in (
        ("number", ["1"], 1),
        ("head", ["head"], "head"),
        ("branch", ["--branch", "main"], Branch("main")),
        ("tag", ["--tag", "v1"], Tag("v1")),
        ("commit", ["--commit", commit], Commit(commit)),
    ):
        succeed("add", alias, repository.url, *args, "--path", "examples/work")
        source = load_project(root).config.sources[alias]
        assert isinstance(source, GitSource) and source.selector == selector


def test_add_rejects_two_selectors(path: Path, repository: Repository) -> None:
    before = path.read_bytes()
    code, _ = run("add", "new", repository.url, "1", "--branch", "main")
    assert code == 2
    assert path.read_bytes() == before


def test_add_offers_head_without_releases(path: Path, repository: Repository) -> None:
    repository.git("tag", "--delete", "v1")
    commit = repository.git("rev-parse", "--short=7", "HEAD")
    args = ("add", "new", repository.url, "--path", "examples/work")
    before = path.read_bytes()
    for answer in ("n\n", ""):  # Empty input is a script that cannot answer.
        code, output = run(*args, answer=answer)
        assert code == 1
        assert f"no releases, but it has a valid suite at head ({commit})" in output
        assert path.read_bytes() == before
    code, output = run(*args, answer="\n")
    assert code == 0, output
    source = load_project(Path.cwd()).config.sources["new"]
    assert isinstance(source, GitSource) and source.selector == "head"


def test_add_does_not_offer_head_for_an_invalid_suite(
    path: Path, repository: Repository
) -> None:
    repository.git("tag", "--delete", "v1")
    output = fail(path, "add", "new", repository.url, "--path", "examples")
    assert "expected an instructions/ or skills/" in output
    assert "Follow head" not in output


def test_add_missing_release_does_not_offer_head(
    path: Path, repository: Repository
) -> None:
    output = fail(path, "add", "new", repository.url, "7", "--path", "examples/work")
    assert "v7 not found. Available releases: v1" in output
