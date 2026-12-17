# Catnip

Catnip is a Python CLI for sharing coding agent instructions and skills across
projects. The [model](docs/model.md) describes the intended behavior and the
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
inputs for development. Fetching and generating agent files are planned.

## Initialize a consumer

Run `uv tool install --editable .` from this checkout. In the project where
you want to use Catnip, run `catnip init`. This creates `.catnip/config.toml`
with all three agents enabled and empty `instructions/` and `skills/` directories
under `.catnip/`. Repeat the command to restore missing directories. Existing
configuration and local content are preserved. Initialization works offline.

## Choose sources and versions

Run these from a consumer project. The URL is illustrative.

```sh
catnip add work https://github.com/example/shared-agents.git --path work
catnip versions work
catnip use work 4
catnip use work --branch dev
catnip remove work
```

`add` follows the latest release unless you give a version, such as `head` or
`--branch dev`. If the repository has no releases, it offers to follow `head`.

`add` and `use` check the suite or version before saving. A failed command leaves
`.catnip/config.toml` unchanged. These commands do not generate agent files yet.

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
