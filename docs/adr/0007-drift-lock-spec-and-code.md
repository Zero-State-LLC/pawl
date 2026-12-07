# ADR 0007: The drift lock between spec and code

Status: Proposed 2026-12-06

## Context

Pawl already treats normative text as protected. Files under `specs/**`,
`docs/adr/**`, `docs/requirements/**` and `contracts/**`, and docstrings marked
`pawl: contract`, block with `SPEC_AUTHORITY_CHANGED` unless a human approves
(`src/pawl/config.py:48`, `src/pawl/contracts.py`, `src/pawl/guard.py:450`).
That stops an agent from rewriting the spec to match its code.

It does not stop the opposite drift. Code can change behavior while the spec
and ADRs stay untouched, and nothing links the two. The contract registry
stores a hash per file, with no list of the code each contract governs.
README admits the gap for unmarked docstrings ("unmarked docstrings remain a
known gap").

Danny's spec standard adds a second layer: a feature with states needs a
written states, events and allowed-transitions table with a diagram, a pure
reducer, and a test for each allowed transition plus a test that each
disallowed one is rejected. That standard is prose today.

## Decision

1. Each contract may declare the code it governs: a `covers` list of globs in
   the drift map (`pawl.drift.toml`, a guard file under ADR 0004).
2. A change to covered code requires one of: the contract file changed in the
   same pull request with human approval (ADR 0005), or a recorded
   acknowledgement that the contract was read and still holds, bound to the
   commit and signed off by an approver.
3. A change to a contract requires the covered proofs (ADR 0006) to pass.
4. A path marked stateful carries a machine-checkable model: a transitions
   table (or a TLA+ spec with a TLC config) next to the spec. Pawl checks that
   the table parses, that every allowed transition has a named test, and that
   every disallowed transition has a rejection test. When a TLC model exists,
   CI also runs it, plus a deliberately broken config that must fail.
5. Drift findings name the contract, the covered file, and the command to
   acknowledge or update.

## Consequences

- Spec and code move together or the pull request says why not.
- Acknowledgements are cheap but recorded, so they cannot become a habit
  without showing up in the ledger.
- TLA+ checking needs Java and TLC in CI; adopters without it use the
  transitions-table form only.

## Enforcement

| Rule | Mechanism | State |
| --- | --- | --- |
| Spec and ADR edits need human approval | `SPEC_AUTHORITY_CHANGED` | Built |
| Code to contract map | `pawl.drift.toml`, `pawl drift check` | Not built |
| `DRIFT_UNACKNOWLEDGED` finding on covered code | New guard rule | Not built |
| Transitions table parsed, one test per transition, rejections tested | `pawl states check` | Not built |
| TLC run plus a broken config that must fail | CI job in the adopter, helper in `pawl` | Not built. See the `implicit-state-machine-tla` skill for the method |
| Registry file protected | Add `pawl.drift.toml` to `DEFAULT_PROTECTED` | Not built |
