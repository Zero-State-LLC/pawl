# PR #53: offline initialization test and read-only rollback

Observed November 14, 2026 PT. Both findings were reproduced on
`fb7a5885b2ae4463c5770fb331a256383064bae5` and corrected in source commit
`cf958519cbba63d961da20cc82b304e2cce1ecee` (tree
`a8ce354edda2abff79cf96d82ca8dbe33a0ea855`).
The evidence commit adds only this packet and a CLI-generated baseline/debt
update. It does not change the tested implementation or test source.

## Reproduction and fixes

P1: With uppercase and lowercase HTTP, HTTPS and ALL proxy variables set to
`http://127.0.0.1:9`, and both NO_PROXY variants empty, the unchanged
`tests/test_cli.py::test_init_detects_pytest` failed with exit 2 instead of 0.
The self gate reported exactly that identity as `NEW_FAILURE` among 492 tests.
The initial attempt set only uppercase variables; the inherited lowercase
settings still allowed the request. The blocked reproduction uses both cases.

A module-local autouse fixture now supplies deterministic release hashes to
CLI orchestration tests. All original test bytes and assertions remain intact.
A new test calls the original detection test with urlopen set to fail if called,
then verifies both hashes in the workflow. A second test overrides the fixture
with unavailable metadata and verifies exit 2, unchanged existing files and no
workflow or transaction directory. Production hash lookup and fail-closed
behavior are unchanged. Supply-chain tests retain their own real lookup/error
coverage and are outside this fixture's scope.

P2: As uid 1000, initialize with `--force --github`, explicit hashes, an existing
mode-0444 pawl.toml, and an existing mode-0555 .github directory. Creating
.github/workflows fails after the configuration has been replaced. Before the
fix, initialization returned 2 with `rollback incomplete` and left the new
configuration behind. After the fix, it returns 2 with `rolled back`, restores
the original bytes and mode, removes the newly created baseline and debt log,
and leaves no transaction staging directory.

Rollback now uses os.replace on the staged backup. The backup already has the
original bytes and mode, so restoration requires permission on the directory,
without writing through the read-only destination. Six new failure cases
cover modes 0400, 0444 and 0555, each with a later mkdir or replacement failure.
They enforce read-only writes even under root, verify bytes and permissions,
and check removal of new files/directories. All six failed before the fix and
passed afterward. A seventh case verifies successful forced initialization
preserves the original read-only mode.

## Qualification

| Check | Observed result |
| --- | --- |
| Targeted CLI/init/supply-chain suite | 48 passed |
| Linux Python 3.11.18 make check, blocked proxies | 504 passed, zero skipped, 90.44% coverage |
| Linux Python 3.12.14 make check, blocked proxies | 504 passed, zero skipped, 90.44% coverage |
| Linux Python 3.13.18 make check, blocked proxies | 504 passed, zero skipped, 90.44% coverage |
| Lint, formatting, strict types | PASS on all three interpreters |
| Action pinning | 20 references pinned and allowed |
| Baseline tightening, two orders | 492 -> 501, no loosening or order dependence |
| Existing-test integrity | Original bytes and AST statements preserved, additions only |
| sdist then wheel build, twine strict | PASS |
| Same wheel installed outside source, all three Python minors | PASS |
| Wrong wheel hash and wrong expected version | Both rejected, no success receipt |

The full suite used Go 1.27.4, Rust/Cargo 1.100.0 and Node 24.22.1. Initial full
runs exposed an environment setup issue: /usr/bin/go was a different program
and Cargo was absent. Isolated real toolchains were installed and all three
full checks were rerun successfully. No runtime test was skipped or changed.

The self gate first refused the nine unbaselined regression cases, as intended.
`pawl update --json` recorded them under two orders without loosening. The final
blocked-proxy self-gate receipt is `self-offline-final.json`.

The development wheel/sdist retain version 0.5.0. They are local validation
artifacts, not a replacement for the published release. Artifact hashes and
log hashes are in manifest.json. This evidence does not qualify native Windows,
macOS, a new version, or a future merged release candidate.

## Independent review and merge hold

`pawl guard --base 651ea6d8c0e11ba7eae5ecb98e5ad822b8293e04 --replay --json`
correctly stops with REPLAY_MIGRATION_INVALID because this local run has no
independent commit-bound label event. That is not a guard or replay PASS.
No approval was synthesized and no --approved override was used.

Prabu must review the final PR head, including the fixture and baseline
additions, then apply pawl-approved to that exact commit. The earlier label
and review do not authorize this update. Require the label-triggered Pawl
check and full guard replay to pass before merge. The original-test replay
restores base test source, so its legacy PyPI dependency is not covered by the
new fixture; this packet claims an offline self-gate PASS, not offline legacy
replay qualification. Publication remains HOLD under the existing release plan.
