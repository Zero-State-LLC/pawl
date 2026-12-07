# ADR 0008: Test selection by changed paths, full run on core changes

Status: Proposed 2026-12-06

## Context

`pawl check` runs every suite on every pull request. Adopters with large
suites feel it. Noema #1147 gates a Python suite of 738 tests and a Worker
suite of 4005 tests, the Worker one with `--maxWorkers=1`, under a 90 minute
job timeout. Running everything is the safe default, but it makes agents slow
and makes the gate expensive to run locally.

Selection is risky for a ratchet. A missing test id looks like a deleted test,
and a changed file can break a test that was not selected. `pawl check
--incremental` in open PR #41 reuses a cached report when it can; that is a
cache, not selection by changed files.

## Decision

1. Selection uses the golden-path registry (ADR 0006): changed files map to
   paths, paths map to proofs, and the proofs plus any test files changed in
   the pull request run.
2. A full run is required when any of these changed: a guard file (ADR 0004),
   shared configuration (conftest, runner config, dependency locks), a file
   owned by no path, or the registry itself.
3. `main` and the scheduled run are always full. Selection applies to pull
   request runs and local agent runs only.
4. Unselected ids are carried forward from the base baseline. They are not
   missing, and they are not passing. The report says how many were carried.
5. Selection can only add work relative to the registry, never drop a proof.
   If the mapping cannot be computed, the run is full.
6. The local hook may select; the CI gate must run the same selection rules
   or a superset.

## Consequences

- Faster agent loops and cheaper pull request runs on large suites.
- A wrong map can hide a break until the next `main` run. The mitigation is
  rule 3, plus the registry reviews in ADR 0004.
- The report shows selected, carried and full-run reasons, so reviewers see
  what was not run.

## Enforcement

| Rule | Mechanism | State |
| --- | --- | --- |
| Path to proof selection | `pawl check --select-changed --base REF` | Not built |
| Full-run triggers | List in the selection module; test per trigger | Not built |
| Carried ids reported, not counted as passing | Report schema addition in `docs/JSON.md` | Not built |
| Main and scheduled runs full | Workflow template in `pawl init --github` | Not built |
| Replay of changed tests stays scoped | `narrow_replay` in `src/pawl/replay_scope.py` | Built for replay only. PR #44 forces full replay on shared config |
