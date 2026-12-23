# ADR 0009: An independent agent may approve a gate change

Status: Proposed 2026-12-23

## Context

A gate change needs the `pawl-approved` label from a listed person who is not the
author. This repository lists one person, and agents open pull requests under
that person's login. No approval is possible: `refuse_pr_author` refuses the only
approver. The owner asked for a review that does not need another human.

## Decision

1. `guard.agent_reviewers` lists GitHub App logins that may approve. It is read
   from the base branch, like `approvers`. It is empty by default.
2. An agent approval names the reviewed commit in its label. An agent never
   approves a pull request it opened, whatever `refuse_pr_author` says.
3. An agent approval clears only the findings in `AGENT_APPROVABLE`. Review
   policy, bypasses, replay failures, and escalations stay with the owner.
4. A new finding, `REVIEW_POLICY_CHANGED`, marks a change to who or what reviews.
   It appears only when an agent reviewer is configured.
5. Pawl, not the model, decides whether verdicts count: `pawl review verify`.
6. A loosening still needs its Reason in the debt log.

## Alternatives

- **Turn off `refuse_pr_author`.** The author approves their own change.
- **Let the authoring agent review itself.** It holds the incentive the gate is
  there to check.
- **Drop approval for some paths.** Then nothing looks at those changes.

## Consequences

- Routine gate changes need no person. The owner handles the short list.
- The reviewer App key becomes a credential that can approve.
- ADR 0005 (proposed) says an approver is never a bot. If it is accepted, that
  line becomes "never an unlisted bot".
