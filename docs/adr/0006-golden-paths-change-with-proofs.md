# ADR 0006: Golden paths change only with their proofs passing

Status: Proposed 2026-12-06

## Context

Pawl ratchets tests by id, but it has no idea which tests prove which
behavior. A suite of thousands of ids says nothing about which ones guard
the paths that matter. The pattern Danny shared (KingBootoshi's golden-path
lock, saved at `/home/box/prompt-library/golden-path-lock-kingbootoshi.md`)
names those paths, gives each one an entry point, a state owner, owner files,
and a proof, then refuses changes that do not carry the proof.

Pawl has no such registry. What exists nearby is not it:

- `pawl.contracts.json` registers normative files by hash
  (`src/pawl/contracts.py:23`), not paths of behavior.
- PR #41 adds `.pawl/registry.csv`, which is a log of escalations
  ("honest negatives"), and `pawl check --incremental`, which reuses a cached
  report. Neither maps behavior to files or tests.

## Decision

1. A repository that adopts golden paths keeps one registry file,
   `pawl.paths.toml`, a guard file (ADR 0004). Each path has:
   `name`, `entry` (the user or API entry point), `state` (the single owner of
   its state), `owner_files` (globs), `proofs` (test ids or globs, at least
   one end to end), and optionally `spec` and `model` (ADR 0007).
2. Every owner file belongs to exactly one path. A file claimed by two paths,
   or a path with no proof, is a registry error (exit 2).
3. A change that touches an owner file passes only if all of that path's
   proofs ran in this run and passed. A proof that was skipped, deleted,
   selected out, or quarantined fails the rule (this stacks on the existing
   ratchet; it does not replace it).
4. Adding or removing a path, an owner file or a proof is a protected change
   (ADR 0004). Removing a proof is loosening (ADR 0005).
5. Failure output names the path, the missing proof, and the command that
   runs it.

## Consequences

- "Which tests matter for this change" gets a written, reviewed answer.
- Agents get a short list of proofs to run instead of the whole suite.
- The registry is one more file to keep honest. An empty or stale registry
  must show up as a finding rather than quietly pass.

## Enforcement

| Rule | Mechanism | State |
| --- | --- | --- |
| Registry schema and uniqueness | `pawl paths check`, `src/pawl/paths.py` | Not built |
| Owner-file change requires proofs green | New guard rule `PATH_PROOF_MISSING`, reading the check report | Not built |
| Registry changes are protected | Add `pawl.paths.toml` to `DEFAULT_PROTECTED` | Not built |
| Stale or empty registry reported | `pawl doctor` finding | Not built (doctor is draft PR #51) |
| Proof ids cannot disappear | Existing ratchet on test ids | Built |
