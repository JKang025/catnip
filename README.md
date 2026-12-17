# Catnip

Catnip is a Python CLI for sharing coding agent instructions, rules, and skills
across projects. The [model](docs/model.md) describes the intended behavior and the
[implementation plan](docs/implementation-plan.md) tracks each review step.

## Development

With uv and Python 3.12 or newer, run these from the repository root.

```sh
uv sync --locked
uv run catnip --help
uv run catnip version
uv run ruff format --check
uv run ruff check
uv run pyrefly check
uv run pytest
```

Pyrefly checks application code and tests with the strict preset.
Keep unit tests in a sibling `test/` directory beside the code they cover.
For example, `src/catnip/test/test_cli.py` covers `src/catnip/cli.py`.

## Example suites

[Personal](examples/personal) and [work](examples/work) are independent suites
in the same Git repository. The [consumer](examples/consumer/.catnip/config.toml)
follows the latest commit of both and adds a local instruction and skill. These are sample
inputs for development. Generating agent files is planned.

## Initialize a consumer

Run `uv tool install --editable .` from this checkout. In the project where
you want to use Catnip, run `catnip init`. This creates `.catnip/config.toml`
with all three agents enabled and empty `instructions/`, `rules/`, and `skills/`
directories under `.catnip/`. Repeat the command to restore missing directories. Existing
configuration and local content are preserved. Initialization works offline.

## Write instructions, rules, and skills

- **Instructions** always load. Put Markdown files in `instructions/`.
- **Rules** load when an agent works on matching files. Put Markdown files in
  `rules/` and list the files in frontmatter, such as `paths: ["**/*.py"]`.
- **Skills** load for a task. Put a folder with a `SKILL.md` in `skills/`.

All three can be grouped in folders, and work the same in a shared suite and in
your project's `.catnip/`.

## Choose sources and versions

Run these from a consumer project. The URL is illustrative.

```sh
catnip add work https://github.com/example/shared-agents.git --path work
catnip pin work
catnip use work --branch dev
catnip use work latest
catnip remove work
```

A source follows the newest commit on its repository's default branch, so the
repository needs no tags or releases. `pin` keeps the current commit until you
run `use` again. The choice is saved in `.catnip/config.toml`.

Edit `.catnip/config.toml` to use only part of a source. `*` matches within one
folder and `**` matches any depth. Select a skill by its folder under `skills/`.

```toml
[sources.work]
git = "https://github.com/example/shared-agents.git"
path = "work"
version = "latest"
rules = ["languages/*"]
exclude_skills = ["write-tests"]
```

A path without wildcards must exist in the suite, so a typo is an error.

Each command checks its change before saving. A failed command leaves the file
unchanged. These commands do not generate agent files yet.

## Type conventions

- Annotate parameters and return values, including `-> None` in tests. Let
  Pyrefly infer local variables. Python supplies the type of `self` and `cls`.
- Accept `object` for unknown input. Narrow it with `isinstance` or validate decoded
  input in `validation.py` before constructing a frozen dataclass. Keep unavoidable
  `Any` at the integration boundary.
- Mark overridden methods with `@override` from `typing`.
- Prefer frozen records, tuples, frozensets, and read-only mappings. A read-only
  mapping protects its keys and bindings. Its values can still contain mutable
  data, so avoid mutating nested metadata.
- For a necessary suppression, include the diagnostic code and explain why it
  is safe on the same line. For example, `# pyrefly: ignore[explicit-any] # Vendor callback requires this exact signature`.
  Remove the suppression when it becomes unnecessary.
