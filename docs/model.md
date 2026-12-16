# Catnip model

Draft for review · [Implementation plan](implementation-plan.md)

Catnip combines instructions and skills from Git repositories and the current project. It generates files for Codex, Claude Code, and Gemini CLI. The agents use those files directly.

## One repository, two snapshots

A **suite** is a directory containing `instructions/`, `skills/`, or both. A **source** is a project's named reference to a suite. A repository can contain several suites or be a suite at its root.

```text
shared-agents/
├── personal/
│   ├── instructions/general/comments.md
│   ├── instructions/languages/python.md
│   └── skills/code-review/SKILL.md
└── work/
    ├── instructions/conventions.md
    └── skills/write-tests/SKILL.md
```

Git tags version the **whole repository**. If `v2` points to commit A and `v4` points to commit B, a project can combine `personal/` from A with `work/` from B. Each source selects a snapshot independently. There are no per-suite or per-file tags. A source can also follow a branch, an arbitrary tag, or a fixed commit.

## Consumer project

Run these commands from the project that will use the suites. The URL is illustrative.

```sh
catnip init
catnip add personal https://github.com/example/shared-agents.git --path personal
catnip add work https://github.com/example/shared-agents.git --path work
catnip use personal 2
catnip use work 4
```

`init` creates `.catnip/`. The CLI records the sources and version choices in `.catnip/config.toml`. Users can edit this same file to narrow the selections, as shown for Python below.

```toml
agents = ["codex", "claude", "gemini"]

[sources.personal]
git = "https://github.com/example/shared-agents.git"
path = "personal"
version = 2
instructions = ["general/**", "languages/python.md"]
skills = ["*"]

[sources.work]
git = "https://github.com/example/shared-agents.git"
path = "work"
version = 4
instructions = ["**"]
skills = ["*"]
```

Patterns are relative to each suite's `instructions/` or `skills/` directory. Languages and frameworks are ordinary paths. A skill is any folder under `skills/` containing `SKILL.md`, so skills can be grouped in folders such as `skills/python/lint/`. Skill patterns match that folder path. Omit `path` for a root suite. A relative `local` path is relative to the project root. Local project content in `.catnip/instructions/` and `.catnip/skills/` is always included, subject to agent targeting.

### Editing and applying configuration

**`.catnip/config.toml` is the single source of truth for project settings.** To change the personal suite from v2 to v3, either edit `version = 3` under `[sources.personal]` and run `catnip sync`, or run `catnip use personal 3`. Both produce the same configuration and generated files given the same source snapshots.

Commands that change source settings (`add`, `use`, and `remove`) preserve comments and unrelated settings, save the edit, then run a full sync automatically. To batch several changes, edit the file directly and sync once.

Every sync reads the file from disk and leaves it unchanged. If resolution or compilation fails, keep the saved configuration and previous outputs, report the error, and let the user retry with `catnip sync`.

### Version behavior

| Command | Effect |
| --- | --- |
| `catnip use personal 2` | Select the repository's `v2` tag and keep that selection on future syncs. |
| `catnip use personal latest` | Follow the highest integer tag, comparing numerically. This is the default for Git sources. |
| `catnip use personal head` | Follow the default branch, including unreleased changes. |
| `catnip use personal --branch dev` | Follow a named branch. |
| `catnip use personal --tag v0.1.0` | Select any tag by exact name. |
| `catnip use personal --commit <sha>` | Select a fixed commit by its full hash. |
| `catnip versions personal` | List repository-wide integer releases and their commits. |
| `catnip sync` | Resolve all selections and regenerate the project. |
| `catnip release` | In a source repo, tag the current commit with the next integer and publish the tag. |

Each Git source sets at most one selector key. With none, it uses `version = "latest"`.

```toml
version = 4          # a release number, "latest", or "head"
branch = "dev"
tag = "v0.1.0"
commit = "9f2c1ab…"  # full hash
```

Releases are tags matching `v` followed by a positive integer without leading zeros, like `v1` and `v10`. Ignore tags like `v0.1.0` and `v01`. Annotated tags select the commit they point to. `use` does not apply to local sources, which have no versions. Point `git` at a local clone instead to select its versions. If no integer tag exists, suggest `head`. If a selected suite is missing at a revision, report the alias, path, and revision before writing anything.

Catnip keeps no lockfile, persistent cache, or installation records. Each sync fetches Git snapshots into temporary storage and discards them on exit. A fresh sync of `latest` or `head` can change the output. A numbered pin assumes the publisher keeps release tags immutable.

## Data models

These records exist in memory during a command. Project settings live in `.catnip/config.toml`.

| Record | Fields | Meaning |
| --- | --- | --- |
| Project | root, agents, ordered sources | Consumer directory and enabled targets. |
| Source | alias, location, instruction patterns, skill patterns | One named import. Aliases are unique within the project. |
| GitLocation | Git URL, suite path, selector | Selector is a release number, `latest`, `head`, a branch, a tag, or a full commit hash. |
| LocalLocation | directory | Live suite checkout for development. No version selector. |
| ResolvedSource | alias, suite root, optional commit and release | Exact input directory for this run. Local content may be uncommitted. |
| Suite | instructions, skills | Parsed content of one directory. |
| Instruction | relative path, Markdown body, targets | One selectable Markdown file. |
| Skill | source folder, name, description, body, targets, metadata, bundled files | One directory with a `SKILL.md` entry point and optional resources. Output is flattened to a folder named `name`. |
| Artifact | project-relative destination, bytes, executable flag, origins | One planned output file. Origins identify contributing inputs. |

## From source to generated files

An instruction or skill can restrict its audience using frontmatter. Omit `agents` or use `agents: all` to target every enabled agent.

```markdown
---
agents: [claude, codex]
---

Explain why a workaround is needed and when it can be removed.
```

1. Resolve sources in config order. Read the project-local suite last.
2. Match paths, deduplicate overlapping matches, and sort by relative path within each source.
3. Intersect each item's targets with the project's enabled agents. Strip Catnip-only metadata and preserve supported skill metadata.
4. Build each agent's instructions and skill files in memory. Report both origins if two selected skills have the same name for one agent.
5. Reject symlinks inside source suites. Validate destinations before writing. Reject paths that escape the project or traverse symlinks. Never execute fetched skill scripts during sync.

| Agent | Generated instructions | Candidate skill location |
| --- | --- | --- |
| Codex | `AGENTS.md` | `.agents/skills/` |
| Claude Code | `CLAUDE.md` | `.claude/skills/` |
| Gemini CLI | `GEMINI.md` | `.gemini/skills/` |

Agents discover skills only one level deep and show the model a flat list of names and descriptions, so each skill is written to `<skill location>/<name>/`. Names follow the [Agent Skills spec](https://agentskills.io/specification): 1 to 64 characters of lowercase letters, digits, and hyphens.

**Compatibility question for review.** Gemini can also discover `.agents/skills/`. Separate output folders alone may expose a Codex-only skill to Gemini. Test discovery with both agents enabled. If a selection cannot be represented faithfully, report the conflict before installing.


## Generated output is disposable

Edit the source suite or the project’s `.catnip/` inputs, then run `catnip sync`. Direct edits to generated output are lost on the next sync.

Mark each generated instruction file and each skill’s `SKILL.md` with this comment after any frontmatter.

```html
<!-- Generated by Catnip. Edit the source and run catnip sync. -->
```

The marker on `SKILL.md` covers the whole generated skill directory, including scripts and resources. Copy bundled files verbatim. Sync replaces marked outputs in full and removes marked outputs no longer selected, even if edited. There are no hashes, edit checks, or ownership manifests.

Leave unrelated files alone. If an unmarked file or skill occupies a required destination, stop before writing and identify the conflict. Move handwritten content into the source before retrying.
