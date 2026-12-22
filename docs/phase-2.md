# Phase 2 — Sources and versions

Draft for review · [Implementation plan](implementation-plan.md) · [Model](model.md)

Phase 2 turns a source in `.catnip/config.toml` into parsed suites in memory. It covers D05 to D08. Each diff branches from the previous one. The stack lands before Phase 3 starts.

## Decisions

| # | Topic | Decision |
| --- | --- | --- |
| 1 | Frontmatter | Parse YAML frontmatter with `yaml.safe_load`. Add `pyyaml` and `types-pyyaml`. |
| 2 | Errors | Every suite error names the file relative to the suite root, for example `skills/code-review/SKILL.md: name: expected a nonempty string`. |
| 3 | Skill layout | A skill is any folder under `skills/` that contains `SKILL.md`, at any depth. Skill patterns match that folder path, such as `python/*`. The compiler flattens output to `<agent dir>/<name>/`, using the frontmatter `name`, because agents only discover skills one level deep and the model never sees folders. |
| 4 | Skill names | Follow the [Agent Skills spec](https://agentskills.io/specification): 1 to 64 characters of `a-z`, `0-9`, and `-`, with no leading or trailing hyphen and no `--`. Names are unique within a suite. Collisions between sources are reported in D11. |
| 5 | Symlinks | Reject any symlink inside a suite, naming its path. Check out snapshots with `core.symlinks=false` as a backstop. This keeps a fetched link such as `notes.txt -> ~/.ssh/id_rsa` from being copied into the project. |
| 6 | Selectors | Versions belong to the consumer. A Git source sets at most one of `version`, `branch`, `tag`, or `commit`. With none set, it uses `version = "latest"`, the newest commit on the default branch. `latest` is the only value of `version`. `commit` must be a full hash. |
| 7 | No releases | Catnip gives tags no special meaning and keeps no release numbers, registry, or lockfile. Source repositories need no setup. To hold a version, `catnip pin` writes the current commit to the config. Annotated tags use the commit from their peeled `^{}` line in `git ls-remote`, not the tag object. |
| 8 | Fetching | Fetch branches and tags by name with `--depth 1`, then confirm the commit matches what resolution saw. Fetch a commit by hash. If the server refuses, fetch all branches and tags, then check out the hash. |
| 9 | Isolation | Each run fetches into a temporary directory that is deleted on exit, including on errors and Ctrl-C. Catnip never reads or changes the user's own clones. Git already runs as a subprocess, so a separate Python process is unnecessary. Disable hooks and submodules, and set `GIT_TERMINAL_PROMPT=0`. |
| 10 | Edit commands before sync | Until D17 adds sync, `add` fetches and parses the suite before saving, and `use` and `pin` confirm the selector resolves. PR descriptions state that the automatic sync arrives in D17. |
| 11 | Explicit defaults | `add` writes `git`, `path` (`"."` for a root suite), the selector (`version = "latest"` unless given), `instructions = ["**"]`, and `skills = ["*"]`. [Phase 3](phase-3.md) adds `rules` and changes the skills default to `["**"]`. |
| 12 | Local sources | A relative `local` path is relative to the project root. `use` and `pin` on a local source fail with a hint. A local folder has no versions, but `git = "../shared-agents"` gives a local clone tags, branches, and commits. |
| 13 | Test repos | A shared `conftest.py` fixture builds a temporary repository from `examples/` and serves it over `file://`. Tests use real `git`, not mocks. |

## D05 · Read suites from disk

Add `src/catnip/suite.py`.

```python
class SuiteError(ValueError): ...


def load_suite(root: Path) -> Suite: ...
```

- Fail if `root` has neither `instructions/` nor `skills/`.
- Read each `instructions/**/*.md` as an `Instruction`. Reject other files under `instructions/`.
- Read each folder containing `SKILL.md` as a `Skill`. Reject a skill nested inside another skill. List the skill's other files as resources.
- Split leading `---` frontmatter, decode UTF-8, and validate with `parse_instruction` and `parse_skill`.
- Reject symlinks and invalid or duplicate skill names.
- Add the source folder path to `Skill` in `models.py`, because it can differ from `name`.

**Tests:** parse `examples/personal`, `examples/work`, and `examples/consumer/.catnip`, ignoring its `config.toml`. Add a nested skill fixture. Check that each error names its file, including bad YAML, missing `name`, an invalid name, a duplicate name, a symlink, a stray file, and an empty suite.

## D06 · Fetch temporary Git snapshots

Add `src/catnip/git.py` with the Git commands, and `src/catnip/snapshots.py` with `snapshots`. Keeping `snapshots` apart lets it use `refs.py` in D07, which itself imports `run_git`, without an import cycle.

Make `latest` the only value of `version`, and remove `release` from `ResolvedSource`.

```python
# Hardened environment, timeout, and stderr in errors.
def run_git(*args: str, cwd: Path) -> str: ...


# Returns the fetched commit.
def fetch_snapshot(url: str, ref: str, paths: Sequence[str], into: Path) -> str: ...


@contextmanager
def snapshots(project: Project) -> Iterator[list[ResolvedSource]]: ...
```

A sync walks through these steps.

1. Create a temporary directory.
2. Run `git init` there, then `git fetch --depth 1 <url> <ref>`.
3. Reject symlinks listed in the commit, because a checkout with `core.symlinks=false` turns them into regular files. Check out only the selected suite paths, with symlinks and hooks off.
4. Yield a `ResolvedSource(alias, root, commit)` for each source.
5. Delete the directory on exit.

Sources that share a URL and commit share one fetch. A missing suite reports alias, path, and revision, such as `personal: examples/personal not found at 9f2c1ab (latest)`. Local sources resolve to their directory, relative to the project root.

Until D07, every Git source follows `latest`.

**Tests:** read two suites from one repository with one fetch. Check that the temporary directory is gone after normal exit and after an exception. Check that a missing path names alias, path, and commit. Cover fetch by branch, by tag, and by commit, including the fallback when a fetch by hash is refused.

## D07 · Resolve latest, branches, tags, and commits

Update `models.py` and `validation.py` for the selector keys, and add `src/catnip/refs.py`.

```python
@dataclass(frozen=True)
class Branch:
    name: str


@dataclass(frozen=True)
class Tag:
    name: str


@dataclass(frozen=True)
class Commit:
    sha: str


# The type of GitSource.selector.
type Selector = Literal["latest"] | Branch | Tag | Commit


# Returns the ref to fetch and the commit it should produce.
def resolve(url: str, selector: Selector) -> Resolved: ...
```

- Run `git ls-remote` once per URL per run, and parse peeled tag lines.
- `latest` resolves the remote's `HEAD`.
- A commit resolves to itself. Only fetching it proves that it exists.
- Wire `resolve` into `snapshots`, and share one fetch between sources that resolve to the same commit.

**Tests:** pin `personal` to an older commit while `work` follows latest, and check that the two suites come from different commits. Check annotated and lightweight tags, missing refs, and that config validation rejects two selector keys, short hashes, and release numbers.

## D08 · `add`, `remove`, `use`, `pin`

Add CLI commands and config helpers built on `edit_config`.

```text
catnip add <alias> <git-url> [--path P] [--branch B | --tag T | --commit C]
catnip remove <alias>
catnip use <alias> (latest | --branch B | --tag T | --commit C)
catnip pin <alias>
```

- `add` appends the source, keeping composition order, and writes explicit defaults. Before saving, it fetches and parses the suite. It rejects an alias that is already in use. When `[sources]` is missing, create it with `tomlkit.table(is_super_table=True)` so that no empty `[sources]` header is written.
- `remove` rejects an unknown alias.
- `use` replaces any selector key with the new one after it resolves, and rejects local sources.
- `pin` replaces the selector with the commit it resolves to now. `catnip use <alias> latest` undoes it.
- None of these commands sync yet. Say so in the PR.

**Tests:** pin one alias while the other follows latest. Check that comments and unrelated keys survive each command. Check that a failed command leaves the file byte for byte unchanged, and that `add` writes the first source under `[sources.<alias>]` without a bare `[sources]` header.
