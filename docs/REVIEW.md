# Agentic review

Some changes need approval: an edited test, a gate file, a loosened baseline. An
independent agent can give that approval, so a second person is not required.

## Why a person was the wrong requirement

The `pawl-approved` label has to come from someone who did not write the change.
In a repository with one owner, whose agents work under that owner's login, no
such person exists. The gate then blocks every gate change, or `refuse_pr_author`
is turned off and the author approves their own work.

What the rule needs is independence, not a human. A reviewer is independent when
the author cannot act as it, cannot choose it, and cannot change what it approved.

## How it works

1. `pawl guard` blocks. The `pawl-review` workflow starts from the base branch.
2. `pawl review prompt` builds the input: the findings and the full diff, marked
   as untrusted. Two reviews run, one per lens. **Integrity** looks for a way the
   change weakens protection. **Necessity** asks whether the code needed it.
3. `pawl review verify` rebuilds the findings from git and checks both verdicts.
4. The reviewer App applies the label `pawl-approved:<first 20 of the commit SHA>`.
5. The label re-runs the `pawl` job. It accepts the label only from a login listed
   in `guard.agent_reviewers` on the base branch.

The reviewer can also be an agent with its own GitHub account instead of an App.
It runs `pawl review prompt` and `pawl review verify` itself, then applies the
label. The gate checks who applied the label and to which commit. It cannot check
that the agent ran the review, so list only an agent you trust to do so.

A verdict counts only when it names the commit under review, answers every
finding once, gives a reason for each, and cites a changed line for each. One
rejection, a missing answer, or malformed output means no approval.

## What stays with the owner

| Finding | Why an agent cannot approve it |
| --- | --- |
| `REVIEW_POLICY_CHANGED` | It decides who reviews: `[guard]` in `pawl.toml`, `pawl*.yml` workflows, CODEOWNERS, and `owner_only` paths |
| `WORKFLOW_BYPASS`, `HOOK_TAMPER`, `DEBT_LOG_REWRITTEN`, `TEST_SHADOWED` | No good change needs them. Fix the change |
| `TESTS_WEAKENED_REPLAY` | The original tests fail on the new code. That is evidence, not a judgment |
| `ESCALATION_OPEN`, `ESCALATION_RESOLVED` | The agent asked a person a question |

These need one person, the owner, and not a second one. For the owner's label to
mean anything, agents must not work under the owner's login.

## Setup

1. Create a GitHub App for the reviewer with Pull requests: write and Issues:
   write. Install it on the repository. Use it for nothing else.
2. Store `PAWL_REVIEWER_APP_ID` as a variable, and
   `PAWL_REVIEWER_APP_PRIVATE_KEY` and `ANTHROPIC_API_KEY` as secrets.
3. Copy `integrations/github/pawl-review.yml` to `.github/workflows/` and pin the
   Pawl release.
4. Add the App to `pawl.toml`:

   ```toml
   [guard]
   agent_reviewers = ["your-reviewer-app[bot]"]
   ```

5. Merge that change with the owner's approval. A branch cannot appoint its own
   reviewer, so this first step is always the owner's.

Any reviewer that prints a verdict matching `pawl review schema` can replace the
one in the workflow.

## Limits

- The reviewer is a language model. The diff can try to persuade it, and it can
  be wrong. It has no tools, two lenses must agree, and the checks above bound
  what a wrong answer can approve. None of that proves a verdict is right.
- A cited line shows that the reviewer pointed at the change. It does not show
  that the reviewer understood it.
- Two lenses on one model can share a blind spot. Use two models if that matters.
- Diffs over 400,000 characters, and binary or undiffable files, are refused.
- Anyone who holds the App key can approve. Rotate it like a deploy key.
