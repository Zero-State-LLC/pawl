# ADR 0003: One canonical gate path, no bypass

Status: Proposed 2026-12-06

## Context

A gate that has two ways through is a gate with one way through: the weaker
one. Pawl today has a clear intended path (`pawl check --ci` and
`pawl guard --ci --replay` in the required `pawl` job), and several side doors
next to it:

- `--approved` on `pawl check` and `pawl guard` lets a caller assert a human
  approval without a label (`src/pawl/cli.py:626`, `src/pawl/cli.py:680`,
  `src/pawl/trust.py:38`). It is meant for local human use. Nothing stops a
  workflow from passing it. Open PR #44 rejects manual approval in CI; it is
  not on main.
- `--bootstrap` accepts the head config when the base has none
  (`src/pawl/trust.py:253`).
- The `pawl` job is only a gate if the ruleset requires it. The `main`
  ruleset requires it today, but with zero required approvals and strict
  status checks off (`docs/REPO_SETTINGS.md`, ruleset 24762283).
- Hooks (`pawl hook stop`, `pawl hook protect`) run where the agent can edit
  them, so they are a convenience, not authority (README, "trust model").
- Adopting repositories keep a second gate next to Pawl (Noema #1147 leaves
  the #1132 skipped-test allowlist on its own jobs).

## Decision

1. There is one gate path: the required `pawl` status check, running the
   pinned `pawl` release against the base branch's gate definition.
2. In CI, the only approval is the commit-bound `pawl-approved` label applied
   by a human (see ADR 0005). `--approved` and `--bootstrap` are local flags
   and are an error in CI.
3. No workflow step in the gate job may use `continue-on-error`, `|| true`,
   `if: false`, or a conditional that skips `pawl check` or `pawl guard`.
4. A repository may add other checks, but none of them may stand in for `pawl`
   or relax a Pawl finding. A second gate that decides the same question
   (for example skipped tests) is either replaced by Pawl or listed in the
   adopter's `pawl.toml` as an explicit companion.
5. Hooks are advisory. A hook result never substitutes for the CI result.
6. Every refusal message names the one sanctioned way forward (fix the code,
   run `pawl escalate`, or ask a human for the label).

## Consequences

- Agents have exactly one route and one failure message to learn.
- Local `--approved` stays useful for humans, but cannot reach main.
- Adopters with an existing skip allowlist (Noema #1132) get a migration task
  instead of two sources of truth.
- A mis-set ruleset becomes a reportable defect instead of a silent hole.

## Enforcement

| Rule | Mechanism | State |
| --- | --- | --- |
| `pawl` is a required check | Repository ruleset; `pawl doctor` reads it (drafts #51, #52) | Ruleset exists. Doctor not on main |
| `--approved` and `--bootstrap` rejected in CI | `pawl check` and `pawl guard` exit 2 when `CI=true` and either flag is set | Not built (PR #44 covers manual CI approval for guard) |
| No bypass constructs in the gate workflow | New `pawl lint-workflow` rule set: fails on `continue-on-error`, `|| true`, `if: false`, `--approved`, `--bootstrap` in the job that runs Pawl | Not built. PR #41 adds an `actions-policy` scan; scope not checked against this list |
| Failure messages name the fix | Table of rule to remedy next to each finding | Partly built for `pawl check` (`src/pawl/check.py:365`). Not built for every guard finding |
