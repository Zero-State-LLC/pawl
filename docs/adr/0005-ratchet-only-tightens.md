# ADR 0005: A ratchet can only tighten; loosening needs a human label and a recorded reason

Status: Proposed 2026-12-06

## Context

The core promise is "code can only move forward". The mechanics exist:
`pawl check` uses the stricter of the base and branch baselines,
`pawl update` tightens freely and loosening needs `--loosen --reason`, which
is written to the append-only debt log (`src/pawl/cli.py:165,650`), and
quarantines expire (`quarantine_max_days`).

The human step is the weak part:

- The `pawl-approved` label counts only for the commit it was applied at and
  is ignored if applied by a bot (`src/pawl/trust.py:81-148`). That is good.
- Who may apply it is not restricted by default: `GuardConfig.approvers` is
  empty and `refuse_pr_author` is false (`src/pawl/config.py:113-114`). This
  repository's `pawl.toml` has both lines commented out (`pawl.toml:28-30`)
  because the agent logs in as the code owner.
- The label carries no reason. A label-approved loosening of `pawl.toml` or
  the baseline leaves only a label event in GitHub, not a line in the debt log.
- The ruleset requires zero approving reviews (`docs/REPO_SETTINGS.md`), so the
  label is the only human step.
- Noema #1147 sets no `[guard]` table either, so any human with triage rights
  can apply the label there.

## Decision

1. A ratchet value (collected count, passing set, metric, skip allowlist,
   quarantine, protected pattern) may move toward stricter without approval.
2. Any move toward looser needs both a `pawl-approved` label applied by a
   named approver (`guard.approvers` must be non-empty in any repository that
   uses the label), and a recorded reason.
3. The reason is a required field of the approval, not a free comment. It is
   written to the debt log or a sibling ledger as an entry marked LOOSENED,
   with approver, commit SHA, pull request and reason.
4. The approver is never the pull request author and never a bot
   (`refuse_pr_author = true`). When only one human exists, the policy records
   that explicitly instead of silently turning the rule off.
5. An approval never clears: replay regressions, an open escalation, or a
   missing proof (ADR 0006). Those need a code fix.
6. Approvals are single-use: one label, one commit, one run.

## Consequences

- Loosening leaves an auditable reason next to the change.
- The one-person case needs an explicit, visible waiver rather than a
  commented-out line.
- A machine account for agents becomes a prerequisite for turning on
  `refuse_pr_author`.

## Enforcement

| Rule | Mechanism | State |
| --- | --- | --- |
| Tighten freely, loosen only with flag and reason | `pawl update`, `BASELINE_LOOSENED` | Built |
| Label bound to commit, human only | `label_approval` in `src/pawl/trust.py:81` | Built |
| Approver allowlist and no self-approval | `guard.approvers`, `guard.refuse_pr_author` | Built as options. Off in the Pawl repo and in Noema #1147 |
| Non-empty `approvers` required when the label is used | Config validation error, or `pawl doctor` finding | Not built |
| Reason required with the label | Reason field read from a PR comment or trailer, appended to the debt log by the report job | Not built |
| Approval cannot clear replay or escalation findings | Guard severity rules | Partly built in open PR #44 |
| Label governance in repo settings | Ruleset: required approving review plus code owner review | Not built (settings are off) |
