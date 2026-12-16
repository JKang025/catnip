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

## Phase 2 — Sources and releases

| Diff | Change | Review check |
| --- | --- | --- |
| D05 | Discover instructions, skills (nested folders allowed), resources, and frontmatter. | Parse both D01 suites and the consumer's local suite. Reject malformed input, invalid or duplicate skill names, and symlinks with file paths. |
| D06 | Fetch temporary Git snapshots by branch, tag, or commit for root and nested suites. | Resolve two directories from one repo with one fetch and discard temporary files on exit, even after errors. |
| D07 | Resolve release tags, `latest`, `head`, and `branch`/`tag`/`commit` selectors. | In a temporary Git repo, select two suites at different commits. Verify v10 beats v9, peel annotated tags, and ignore v0.1.0 and v01. |
| D08 | Implement `versions` and TOML edits for `add`, `remove`, and `use`. | Pin one alias while the other tracks latest. Preserve unrelated TOML. Reject a bad suite or selector before saving. |

Details and decisions: [Phase 2](phase-2.md).

## Phase 3 — Compiler

| Diff | Change | Review check |
| --- | --- | --- |
| D09 | Select arbitrary paths and globs. | Overlapping patterns produce each item once in stable order. |
| D10 | Compose suites and local content per agent. | Filter targets, apply local instructions last, and explain duplicate skill names. |
| D11 | Plan artifacts in memory with paths, contents, modes, and origins. | Identical inputs yield identical plans without writing files. |

## Phase 4 — Agent output and first working sync

| Diff | Change | Review check |
| --- | --- | --- |
| D12 | Render Codex instructions and skills. | Compare exact output and bundled resources against fixtures. |
| D13 | Render Claude Code instructions and skills. | Preserve supported metadata and strip Catnip fields. |
| D14 | Render Gemini output and check shared discovery paths. | Verify actual skill visibility. Reject unsupported target combinations before writing. |
| D15 | Mark generated instructions and skills, then replace them on sync. | Overwrite edited output, remove stale marked outputs, and reject unmarked collisions and symlink traversal. |
| D16 | Run `sync` from disk after every CLI source edit. | Compare `use` with a manual version edit plus `sync` offline. Verify identical outputs, repeatable sync, and recovery after failed compilation. |

## Phase 5 — Inspection and development

| Diff | Change | Review check |
| --- | --- | --- |
| D17 | Add `status` and `diff`. | Show configured selectors and freshly resolved commits and preview file changes without changing the project. |
| D18 | Add `check` and `clean`. | Detect drift and remove marked outputs even if edited while preserving the user's inputs. |
| D19 | Add `add --local` for live suite directories. | Adding a local suite syncs immediately. Later uncommitted edits appear on sync. |

## Phase 6 — Publishing

| Diff | Change | Review check |
| --- | --- | --- |
| D20 | Add `validate` and `release` for source authors. | Publish one repository-wide integer tag to a temporary remote. Reject dirty trees and tag collisions. |
| D21 | Finish install, quickstart, command reference, and trust guidance. | Run the documented example in a fresh project. |

Use temporary Git repos built from the example suites for version tests. The examples need no separate remote or public tags. For the public quickstart, select `head` until the repository has an integer release.
