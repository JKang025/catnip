# Phase 5 & 6 — Inspection, local development, validation, and publishing

Draft for review · [Implementation plan](implementation-plan.md) · [Model](model.md)

Phase 5 adds day-to-day inspection and suite-development commands (D18 to D20). Phase 6 adds standalone suite validation and finishes the user documentation (D21 to D22).

## Decisions

| # | Topic | Decision |
| --- | --- | --- |
| 1 | `status` | Prints enabled agents and every configured source in composition order, showing each Git source's configured selector and freshly resolved commit (or `local` path for local sources) without modifying any files. |
| 2 | `diff` | Runs the same compilation and preflight checks as `sync`, compares planned outputs and stale marked outputs against disk, and prints unified text diffs (or binary/mode summaries) without changing the project. |
| 3 | `check` | Uses the same drift comparison as `diff`. Exits 0 when outputs match the plan, or lists drifted paths (`+`, `~`, `-`) and exits 1 with a prompt to run `catnip sync`. |
| 4 | `clean` | Removes all Catnip-marked generated instructions, rules, and skill directories (even if edited) and prunes empty managed directories, while preserving `.catnip/` inputs and all unmarked handwritten files. Runs completely offline. |
| 5 | `add --local` | Adds a `local = "<path>"` source with explicit default patterns (`["**"]`), rejects Git-only flags (`--path`, `--branch`, `--tag`, `--commit`), validates the local suite before saving, and syncs immediately. Later uncommitted edits appear on `catnip sync`. |
| 6 | `validate` | Walks a suite directory without needing a consumer project or `.catnip/config.toml` and reports every malformed file, invalid frontmatter, symlink, or duplicate skill name in one pass. |
| 7 | Quickstart & trust | Document installation, an offline-reproducible quickstart following `latest`, every CLI command, and trust guidance (reviewing upstream suites, pinning commits with `catnip pin`, symlink rejection, and never executing fetched scripts during sync). Verify the documented quickstart flow in tests. |
