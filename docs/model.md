# Catnip model

Draft for review · [Implementation plan](implementation-plan.md)

Catnip combines instructions, rules, and skills from Git repositories and the current project. It generates files for Codex, Claude Code, and Gemini CLI. The agents use those files directly.

## One repository, two snapshots

A **suite** is a directory containing any of `instructions/`, `rules/`, and `skills/`. A **source** is a project's named reference to a suite. A repository can contain several suites or be a suite at its root.

```text
shared-agents/
├── personal/
│   ├── instructions/general/comments.md
│   ├── rules/languages/python.md
│   └── skills/code-review/SKILL.md
└── work/
    ├── instructions/conventions.md
    └── skills/write-tests/SKILL.md
```

The three kinds of content differ in when an agent loads them.

| Kind | Loaded | Use it for |
| --- | --- | --- |
| Instruction | Always | Short guidance that applies to all work in the project. |
| Rule | When working on files that match its `paths` | Conventions for a language, framework, or directory. |
| Skill | When doing the task it describes | A procedure such as reviewing code. |

Each source follows the newest commit on the repository's default branch unless the project pins it. Versions are chosen by the **consumer**, so a source repository needs no tags, releases, or other setup. Each source selects a snapshot independently: a project can pin `personal/` to commit A while `work/` follows commit B from the same repository. A source can also follow a branch or a tag.

## Consumer project

Run these commands from the project that will use the suites. The URL is illustrative.

```sh
catnip init
catnip add personal https://github.com/example/shared-agents.git --path personal
catnip add work https://github.com/example/shared-agents.git --path work
catnip pin work
```

`init` creates `.catnip/`. The CLI records the sources and version choices in `.catnip/config.toml`. Users can edit this same file to narrow the selections, as shown for the personal suite below.

```toml
agents = ["codex", "claude", "gemini"]

[sources.personal]
git = "https://github.com/example/shared-agents.git"
path = "personal"
version = "latest"
instructions = ["general/**"]
rules = ["languages/python.md"]
skills = ["**"]

[sources.work]
git = "https://github.com/example/shared-agents.git"
path = "work"
commit = "9f2c1ab04de7735b81c6f0a92e4d58c3b7016fa2"
instructions = ["**"]
rules = ["**"]
skills = ["**"]
exclude_skills = ["write-tests"]
```

Patterns are relative to each suite's `instructions/`, `rules/`, or `skills/` directory. `*` matches within one folder and `**` matches any depth. Each list defaults to `["**"]`. Use `exclude_instructions`, `exclude_rules`, and `exclude_skills` to leave items out. A path without wildcards must exist, so a typo or a renamed file is an error. A wildcard can match nothing.

Languages and frameworks are ordinary paths. A skill is any folder under `skills/` containing `SKILL.md`, so skills can be grouped in folders such as `skills/python/lint/`. Skill patterns match that folder path. Omit `path` for a root suite. A relative `local` path is relative to the project root. Local project content in `.catnip/instructions/`, `.catnip/rules/`, and `.catnip/skills/` is always included, subject to agent targeting. The alias `local` is reserved for it.

### Editing and applying configuration

**`.catnip/config.toml` is the single source of truth for project settings.** To move the work suite from a pinned commit to a branch, either replace `commit` with `branch = "dev"` under `[sources.work]` and run `catnip sync`, or run `catnip use work --branch dev`. Both produce the same configuration and generated files given the same source snapshots.

Commands that change source settings (`add`, `use`, `pin`, and `remove`) preserve comments and unrelated settings, save the edit, then run a full sync automatically. To batch several changes, edit the file directly and sync once.

Every sync reads the file from disk and leaves it unchanged. If resolution or compilation fails, keep the saved configuration and previous outputs, report the error, and let the user retry with `catnip sync`.

### Version behavior

| Command | Effect |
| --- | --- |
| `catnip use personal latest` | Follow the newest commit on the default branch. This is the default for Git sources. Also undoes a pin. |
| `catnip pin personal` | Keep the commit that the source currently resolves to, until you change it. |
| `catnip use personal --branch dev` | Follow a named branch. |
| `catnip use personal --tag v0.1.0` | Select any tag by exact name. |
| `catnip use personal --commit <sha>` | Select a fixed commit by its full hash. |
| `catnip sync` | Resolve all selections and regenerate the project. |

Each Git source sets at most one selector key. With none, it uses `version = "latest"`.

```toml
version = "latest"   # the default branch
branch = "dev"
tag = "v0.1.0"
commit = "9f2c1ab…"  # full hash
```

Tag names have no special meaning to Catnip. Annotated tags select the commit they point to. `use` and `pin` do not apply to local sources, which have no versions. Point `git` at a local clone instead to select its versions. If a selected suite is missing at a revision, report the alias, path, and revision before writing anything.

Catnip keeps no lockfile, persistent cache, or installation records. Each sync fetches Git snapshots into temporary storage and discards them on exit. A fresh sync of `latest`, a branch, or a moved tag can change the output. Only a pinned commit always selects the same content. The pin is stored in `.catnip/config.toml`, so everyone working on the project shares it.

## Data models

These records exist in memory during a command. Project settings live in `.catnip/config.toml`.

| Record | Fields | Meaning |
| --- | --- | --- |
| Project | root, agents, ordered sources | Consumer directory and enabled targets. |
| Source | alias, location, include and exclude patterns for each kind | One named import. Aliases are unique within the project. |
| GitLocation | Git URL, suite path, selector | Selector is `latest`, a branch, a tag, or a full commit hash. |
| LocalLocation | directory | Live suite checkout for development. No version selector. |
| ResolvedSource | alias, suite root, optional commit | Exact input directory for this run. Local content may be uncommitted. |
| Suite | instructions, rules, skills | Parsed content of one directory. |
| Instruction | relative path, Markdown body, targets | One Markdown file that is always loaded. |
| Rule | relative path, Markdown body, file patterns, targets | One Markdown file that is loaded for matching files. |
| Skill | source folder, name, description, body, targets, metadata, bundled files | One directory with a `SKILL.md` entry point and optional resources. Output is flattened to a folder named `name`. |
| Composition | instructions, rules, skills | One agent's ordered content. Each item keeps its source alias and directory. |
| Artifact | project-relative destination, bytes, executable flag, origins | One planned output file. Origins identify contributing inputs. |

## From source to generated files

Any instruction, rule, or skill can restrict its audience using frontmatter. Omit `agents` or use `agents: all` to target every enabled agent.

```markdown
---
agents: [claude, codex]
---

Explain why a workaround is needed and when it can be removed.
```

A rule must list the files it applies to. Patterns are relative to the consumer project. Quote them, because YAML gives an unquoted leading `*` another meaning.

```markdown
---
paths: ["**/*.py"]
---

Keep unit tests in a test/ directory beside the module they cover.
```

Rules can be grouped in folders such as `rules/languages/`. Folders organize rules and help select them. Only `paths` decides when a rule applies.

1. Resolve sources in config order. Read the project-local suite last.
2. Match paths, deduplicate overlapping matches, and sort by relative path within each source.
3. Intersect each item's targets with the project's enabled agents. Strip Catnip-only metadata and preserve supported skill metadata.
4. Order each agent's instructions by source, with local instructions last. Report both origins if two selected skills have the same name for one agent. A local skill does not override a shared one.
5. Build each agent's files in memory, including bundled files, before the temporary snapshots are deleted.
6. Reject symlinks inside source suites. Validate destinations before writing. Reject paths that escape the project or traverse symlinks. Never execute fetched skill scripts during sync.

| Agent | Instructions | Rules | Candidate skill location |
| --- | --- | --- | --- |
| Codex | `AGENTS.md` | `.catnip/generated/rules/<alias>/` | `.agents/skills/` |
| Claude Code | `CLAUDE.md` | `.claude/rules/<alias>/` | `.claude/skills/` |
| Gemini CLI | `GEMINI.md` | `.catnip/generated/rules/<alias>/` | `.gemini/skills/` |

Claude Code loads a file in `.claude/rules/` by itself when it works with a file that matches `paths`. Codex and Gemini CLI scope instructions by directory only, so Catnip writes each rule as a plain Markdown file and points to it from `AGENTS.md` and `GEMINI.md`.

```markdown
- Before working on files matching `**/*.py`, read `.catnip/generated/rules/personal/languages/python.md`.
```

The agent decides whether to follow a pointer, so this is less reliable than Claude Code's built-in rules. Phase 4 tests it with both agents. Catnip does not place instruction files in nested project directories. Codex reads only those between the project root and the directory where it starts, and they cannot describe all files of one type.

Agents discover skills only one level deep and show the model a flat list of names and descriptions, so each skill is written to `<skill location>/<name>/`. Names follow the [Agent Skills spec](https://agentskills.io/specification): 1 to 64 characters of lowercase letters, digits, and hyphens. Choose a name that describes the task, such as `write-release-notes`. By default, Codex CLI 0.176 and later shows the model skill names without descriptions.

Gemini CLI discovers workspace skills in both `.gemini/skills/` and `.agents/skills/`, with `.agents/skills/` taking precedence. When both Codex and Gemini are enabled, Catnip rejects Codex-only skills (which Gemini would also see) and differing skills that share a name between Codex and Gemini before writing.


## Generated output is disposable

Edit the source suite or the project’s `.catnip/` inputs, then run `catnip sync`. Direct edits to generated output are lost on the next sync.

Mark each generated instruction file, each rule, and each skill’s `SKILL.md` with this comment after any frontmatter.

```html
<!-- Generated by Catnip. Edit the source and run catnip sync. -->
```

The marker on `SKILL.md` covers the whole generated skill directory, including scripts and resources. Copy bundled files verbatim. Sync replaces marked outputs in full and removes marked outputs no longer selected, even if edited. There are no hashes, edit checks, or ownership manifests.

Leave unrelated files alone. If an unmarked file or skill occupies a required destination, stop before writing and identify the conflict. Move handwritten content into the source before retrying.
