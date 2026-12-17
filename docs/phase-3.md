# Phase 3 — Compiler

Draft for review · [Implementation plan](implementation-plan.md) · [Model](model.md)

Phase 3 turns parsed suites into a list of files for each agent, in memory. It covers D09 to D12. It writes nothing to the project and adds no commands. Each diff branches from the previous one. The stack lands before Phase 4 starts.

```text
snapshots → load_suite → select → compose → plan → files (Phase 4)
  D06          D05, D09    D10       D11      D12
```

## Decisions

| # | Topic | Decision |
| --- | --- | --- |
| 1 | Kinds of content | Instructions always load, rules load for matching files, and skills load for a task. Each has its own folder in a suite. |
| 2 | Rule files | A rule is a Markdown file anywhere under `rules/`. Its `paths` frontmatter is a required list of patterns. A rule without `paths` would always load, which makes it an instruction. `paths` on an instruction is an error that points to `rules/`. |
| 3 | Agents without rules | Codex and Gemini get a plain file under `.catnip/generated/rules/` and a pointer to it in their root instruction file. `generated/` is separate from the inputs that users edit. D13 and D15 write it. |
| 4 | Pattern syntax | `*`, `?`, and `[…]` match within one path segment. `**` matches any number of segments. Python 3.12 has no path matching with `**`, so Catnip has a small matcher. |
| 5 | Default patterns | All three lists default to `["**"]`. The old skills default, `["*"]`, silently skipped skills in nested folders. |
| 6 | Excludes | `exclude_instructions`, `exclude_rules`, and `exclude_skills` remove items after the include patterns apply. |
| 7 | Patterns without a match | An exact path that matches nothing is an error, in both include and exclude lists. A pattern with a wildcard can match nothing. |
| 8 | Order | Sources in config order, then local content. Within a source, sort by path. |
| 9 | Duplicate skill names | An error for each agent that would get both, naming both files. A local skill does not override a shared one. Use `exclude_skills` to choose. |
| 10 | Local content | It has the reserved alias `local`, which names it in messages and in generated rule paths. |
| 11 | Boundary with Phase 4 | D12 provides the planner and the parts that every agent shares. Each agent's layout is a function that D13 to D15 supply. Phase 3 tests use a simple stand-in. |
| 12 | `.DS_Store` | Ignore it anywhere in a suite. macOS creates it, and it would otherwise fail as a stray file or be copied with a skill. |

## D09 · Add rules

- Add `Rule` to `models.py`, `rules` to `Suite`, and `rules` patterns to each source.
- Read `rules/**/*.md` in `load_suite`. Validate `paths` and `agents`.
- Reject symlinks under `rules/` in fetched commits too.
- Create `.catnip/rules/` in `init`, and write `rules = ["**"]` in `add`.
- Ignore `.DS_Store`.
- Move the Python and Rust examples from `instructions/` to `rules/`.

**Tests:** parse nested rules from the examples. Reject missing, empty, and malformed `paths`, `paths` on an instruction, and symlinks under `rules/`.

## D10 · Select paths and globs

Add `src/catnip/selection.py`.

```python
def select(suite: Suite, selection: Selection) -> Suite: ...
```

Add the exclude settings and change the skills default to `["**"]`.

**Tests:** cover the pattern syntax, overlapping patterns, excludes, stable order, and exact paths that match nothing.

## D11 · Compose per agent

Add `src/catnip/composition.py`.

```python
# Reads each suite, applies its patterns, and adds the local suite last.
def load_sources(
    project: Project, resolved: Iterable[ResolvedSource]
) -> list[SelectedSuite]: ...


def compose(
    agents: Agents, suites: Sequence[SelectedSuite]
) -> dict[Agent, Composition]: ...
```

**Tests:** check the example project for each agent. Check source order, local content last, disabled agents, and that skills with one name clash only when an agent would get both.

## D12 · Plan files in memory

Add `src/catnip/planning.py`.

```python
type Layout = Callable[[Composition], Iterable[Artifact]]


def bundled_files(skill: Sourced[Skill], directory: str) -> Iterator[Artifact]: ...


def plan(
    compositions: Mapping[Agent, Composition], layouts: Mapping[Agent, Layout]
) -> tuple[Artifact, ...]: ...
```

- Read bundled files into memory unchanged, with their executable flag.
- Keep one copy of a file that two agents share, such as a generated rule.
- Reject different contents for one destination, paths that differ only in case, a file where another needs a folder, and paths outside the project.
- Sort by destination.

**Tests:** plan the example project from a temporary Git repository, after its snapshot is deleted. Check that two runs give equal plans and that the project directory is unchanged.
