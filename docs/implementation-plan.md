# Catnip implementation plan

Draft for review · [Model and example configuration](model.md)

Start with a minimal base commit on the empty repository's `main`. Each numbered diff is one reviewable PR with its own tests. Stack dependent PRs within a group and land the group before starting the next.

## Phase 1 — Foundation

| Diff | Change | Review check |
| --- | --- | --- |
| D01 | Bootstrap Python 3.12+, uv, Typer, pytest, Ruff, README, and examples. | CLI help runs. `examples/personal/` and `examples/work/` are suites in this repo. `examples/consumer/.catnip/` selects both and adds local content. |
| D02 | Run lint, formatting, type checks, and tests in CI. | A failing check blocks a green build. |
| D03 | Define the records and selectors in the model. | Reject invalid targets, aliases, and version values. |
| D04 | Implement `init` and TOML reading and editing. | Repeated initialization preserves local content and config comments. |

## Phase 2 — Sources and versions

| Diff | Change | Review check |
| --- | --- | --- |
| D05 | Discover instructions, skills (nested folders allowed), resources, and frontmatter. | Parse both D01 suites and the consumer's local suite. Reject malformed input, invalid or duplicate skill names, and symlinks with file paths. |
| D06 | Fetch temporary Git snapshots for root and nested suites, following `latest`. | Resolve two directories from one repo with one fetch and discard temporary files on exit, even after errors. |
| D07 | Resolve `latest` and the optional `branch`, `tag`, and `commit` selectors. | In a temporary Git repo, pin one suite while another follows latest, and check that they come from different commits. Peel annotated tags. |
| D08 | Implement TOML edits for `add`, `remove`, `use`, and `pin`. | Pin one alias while the other follows latest. Preserve unrelated TOML. Reject a bad suite or selector before saving. |

Details and decisions: [Phase 2](phase-2.md).

## Phase 3 — Compiler

| Diff | Change | Review check |
| --- | --- | --- |
| D09 | Add rules as a third kind of content beside instructions and skills. | Parse rules in nested folders. Reject a rule without `paths`. |
| D10 | Select paths and globs, with excludes. | Overlapping patterns produce each item once in stable order. An exact path that matches nothing is an error. |
| D11 | Compose suites and local content per agent. | Filter targets, apply local instructions last, and explain duplicate skill names. |
| D12 | Plan artifacts in memory with paths, contents, modes, and origins. | Identical inputs yield identical plans without writing files. |

Details and decisions: [Phase 3](phase-3.md).

## Phase 4 — Agent output and first working sync

| Diff | Change | Review check |
| --- | --- | --- |
| D13 | Render Codex instructions, rule pointers, and skills. | Compare exact output and bundled resources against fixtures. Check that Codex follows a rule pointer. |
| D14 | Render Claude Code instructions, rules, and skills. | Preserve supported metadata and strip Catnip fields. |
| D15 | Render Gemini output and check shared discovery paths. | Verify actual skill visibility and that Gemini follows a rule pointer. Reject unsupported target combinations before writing. |
| D16 | Mark generated instructions, rules, and skills, then replace them on sync. | Overwrite edited output, remove stale marked outputs, and reject unmarked collisions and symlink traversal. |
| D17 | Run `sync` from disk after every CLI source edit. | Compare `use` with a manual version edit plus `sync` offline. Verify identical outputs, repeatable sync, and recovery after failed compilation. |

Details and decisions: [Phase 4](phase-4.md).

## Phase 5 — Inspection and development

| Diff | Change | Review check |
| --- | --- | --- |
| D18 | Add `status` and `diff`. | Show configured selectors and freshly resolved commits and preview file changes without changing the project. |
| D19 | Add `check` and `clean`. | Detect drift and remove marked outputs even if edited while preserving the user's inputs. |
| D20 | Add `add --local` for live suite directories. | Adding a local suite syncs immediately. Later uncommitted edits appear on sync. |

Details and decisions: [Phase 5 & 6](phase-5.md).

## Phase 6 — Publishing

| Diff | Change | Review check |
| --- | --- | --- |
| D21 | Add `validate` for source authors. | Report every malformed file in a suite without needing a consumer project. |
| D22 | Finish install, quickstart, command reference, and trust guidance. | Run the documented example in a fresh project. |

Use temporary Git repos built from the example suites for version tests. The examples need no separate remote or public tags. The public quickstart follows `latest`, which needs no tags.
