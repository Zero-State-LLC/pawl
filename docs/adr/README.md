# Architecture decision records

Decisions that change how Pawl behaves or what it promises. Format: a short
Markdown file with Status, Context, Decision, Consequences, and (for the base
laws) an Enforcement table that says which check enforces it and whether that
check exists yet.

Files under `docs/adr/**` are contracts (`DEFAULT_CONTRACTS`): editing one
needs a human `pawl-approved` label on that commit.

| ADR | Title | Status |
| --- | --- | --- |
| [0001](0001-added-asserts-allowed.md) | Added asserts allowed | Accepted 2026-10-10 |
| 0002 | Additive test integrity | Proposed in open PR #43, not on main |
| [0003](0003-one-gate-path-no-bypass.md) | One canonical gate path, no bypass | Proposed 2026-12-06 |
| [0004](0004-guard-files-are-protected-paths.md) | Pawl's own guard files are protected paths | Proposed 2026-12-06 |
| [0005](0005-ratchet-only-tightens.md) | A ratchet can only tighten; loosening needs a human label and a recorded reason | Proposed 2026-12-06 |
| [0006](0006-golden-paths-change-with-proofs.md) | Golden paths change only with their proofs passing | Proposed 2026-12-06 |
| [0007](0007-drift-lock-spec-and-code.md) | The drift lock between spec and code | Proposed 2026-12-06 |
| [0008](0008-test-selection-by-changed-paths.md) | Test selection by changed paths, full run on core changes | Proposed 2026-12-06 |

Number 0002 is reserved for PR #43. Rename these files if that PR lands with
a different number.

The base laws 0003 to 0008 draw on the golden-path lock pattern (KingBootoshi,
2026-12-06) and on Danny's spec standard for stateful features. They describe
intent and name the enforcement. Code for the checks marked "Not built" is
separate work.
