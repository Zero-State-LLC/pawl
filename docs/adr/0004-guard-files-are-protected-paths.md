# ADR 0004: Pawl's own guard files are protected paths

Status: Proposed 2026-12-06

## Context

The gate is made of files: config, baseline, debt log, contract registry,
workflow, CODEOWNERS, the Pawl source itself, and the test runner config that
decides what "a test" is. An agent that can edit any of them can change the
answer without touching a test.

Today `DEFAULT_PROTECTED` (`src/pawl/config.py:19`) covers `pawl.toml`,
`pawl.baseline.json`, `pawl.contracts.json`, `.github/workflows/**`,
`.github/CODEOWNERS`, `CODEOWNERS`, `conftest.py`, `pytest.ini`, `tox.ini`,
`sitecustomize.py`, `usercustomize.py`, `*.pth`, and `.pawl/hooks/**`. The debt
log and baseline have dedicated rules (`DEBT_LOG_CHANGED`,
`BASELINE_LOOSENED`, `src/pawl/guard.py:455-480`). Test paths are matched
separately (`DEFAULT_TESTS`, `src/pawl/config.py:35`).

Not covered by default, and not listed in this repository's own `pawl.toml`
(which sets no `extra_protected`): `src/pawl/guard.py`, `trust.py`,
`config.py`, `contracts.py` (the code that decides), `specs/**` as a gate
input beyond the contract rule, `docs/adr/**` beyond the contract rule, and
runner config such as `vitest.config.*`, `jest.config.*`, `package.json`
scripts, `Makefile` and `pyproject.toml` tool tables. `AGENTS.md` tells agents
never to edit several of these, but a prose rule is not enforcement.
`.github/CODEOWNERS` owns `/src/pawl/`, which needs a human review only if the
ruleset requires code owner review; it currently does not
(`docs/REPO_SETTINGS.md`).

## Decision

1. The guard files are a named, closed set, listed in one place:
   gate definition (`pawl.toml`, baseline, debt log, contract registry),
   gate code (`src/pawl/**` in the Pawl repo; the pinned install in adopters),
   CI definition (`.github/workflows/**`, CODEOWNERS), test-runner config, the
   golden-path registry (ADR 0006), and the drift map (ADR 0007).
2. A change to any guard file is `PROTECTED_CHANGED` (block) unless a human
   approval is bound to that exact commit.
3. Adopters must declare their runner config in `extra_protected`.
   `pawl init` writes the detected runner config files into it.
4. A guard-file change never shares a pull request with unrelated product
   changes. The guard reports mixed pull requests as a finding.
5. Protected-path matching fails closed: a pattern that cannot be evaluated
   is a block, not a skip.

## Consequences

- Editing the judge needs a human, the same as editing a test.
- Adopters get a longer default `extra_protected`, which will cause some
  one-time friction when a runner config changes.
- Pawl's own repository enforces the rule on itself.

## Enforcement

| Rule | Mechanism | State |
| --- | --- | --- |
| Guard files block without approval | `PROTECTED_CHANGED` in `src/pawl/guard.py:463,506` | Built for `DEFAULT_PROTECTED` |
| Gate code and runner config in the protected set | Extend `DEFAULT_PROTECTED`; `pawl init` writes `extra_protected` | Not built |
| Pawl repo sets `extra_protected` for `src/pawl/**`, `specs/**` | `pawl.toml` edit (human-approved) | Not built |
| Code owner review required | Ruleset `require_code_owner_review` | Not built (setting is off) |
| Mixed guard and product change reported | New guard finding `GUARD_MIXED_CHANGE` | Not built |
