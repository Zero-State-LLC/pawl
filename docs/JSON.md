# JSON reports and exit codes

Pawl's machine-readable contract. Agents, CI scripts, and PR bots can rely on
everything on this page within one `schema_version`. Fields may be added within
a version; removing a field, renaming a code, or changing a meaning bumps
`schema_version`.

## Exit codes

| Code | Meaning | Commands |
| --- | --- | --- |
| 0 | Pass | all |
| 1 | Regression or tampering found, or an update refused | `check`, `guard`, `update`, `report --exit-status`, `mutate --min-score` |
| 2 | Could not measure or could not establish the gate (fail closed) | all |
| 3 | Preflight failed: fix the environment, not the baseline | `check`, `update`, `init` |

`pawl report` exits 0 by default because it is a renderer (the workflow uses
it to post a comment even when the gate is red). `pawl report --exit-status`
exits with the worst `exit_code` of the reports it read (3 > 2 > 1 > 0).
Both forms exit 2 when there is no report to render. `pawl hook stop` and `pawl hook protect` follow
each harness's own protocol, not this table.

## Common fields

Every JSON document has:

| Field | Type | Meaning |
| --- | --- | --- |
| `schema_version` | int | `1` for this document |
| `tool` | string | `"pawl"` |
| `version` | string | Pawl version |
| `kind` | string | `check`, `guard`, `update`, `report`, or `mutate` |
| `status` | string | `pass`, `fail`, or `error` (`update` also: `written`, `unchanged`, `refused`) |
| `exit_code` | int | The exit code the command returned |

`check` and `guard` also have `generated_at` (UTC, ISO 8601), `config_source`
(where the gate definition came from, for example `origin/main:pawl.toml`),
`notes` (list of strings), and `approval` (`null`, or `{"source": "label" |
"flag", "label": "...", "sha": "<commit>"}`).

| Field | Type | Meaning |
| --- | --- | --- |
| `approval` | object | `null`, or exactly `{"source": "label" \| "agent" \| "flag", "label": "...", "sha": "<commit>"}` |
| `approval_provenance` | object | `null`, or who applied the approval label: `actor` and `actor_type`, the triggering `event` and `action`, `run_id`, `pr` (PR number), and `sha` (the approved commit) |

`approval_provenance` is `null` when there is no approval. Approvals are never
inferred from the label name alone: a label event with no sender, a bot sender,
or (when `[guard] approvers` is set in the trusted base config) a sender outside
that list does not approve; removing the label (`unlabeled`) is recorded as a
revocation note.

## `pawl check --json` (also `.pawl/last-report.json`)

| Field | Meaning |
| --- | --- |
| `error` | Error text when `status` is `error`, else `""` |
| `error_code` | Typed execution or report code when available (`REPORT_LIMIT`, `PARSE_LIMIT`), otherwise null; resource failures never produce partial success |
| `problems` | List of `{code, subject, message, ids, ids_total}`; `ids` holds at most 25 entries |
| `suites` | Per-suite summary: `name`, `failures`, `baseline_failures`, `collected`, `baseline_collected`, `orders` |
| `metrics` | Per-metric: `name`, `value`, `baseline`, `direction` |
| `isolation` | `{suite: {test_id: verdict}}` for new failures re-run alone |
| `scorecard` | Point-in-time counts. Does not affect the verdict. `unbaselined_tests` is the sum of `max(0, collected - baseline_collected)`. `unbaselined_rate` is that sum divided by collected tests, or `0.0` when nothing was collected. `suite_seconds` maps each suite name to its `seconds` |
| `next_steps` | Plain-language steps for the agent |

Problem codes (stable):

`NEW_FAILURE`, `MISSING_TESTS`, `NEWLY_SKIPPED`, `COLLECTION_DROP`,
`UNBASELINED_TESTS`, `ORDER_DEPENDENT_FAILURE`, `STALE_BASELINE`,
`METRIC_REGRESSION`, `NOT_IN_BASELINE`, `SUITE_REMOVED`.

`UNBASELINED_TESTS` means the suite collected more tests than the baseline.
In `identity = "ids"` the `ids` list is the collected ids absent from the
baseline. In `identity = "count"` `ids` is empty and the message carries the
count delta. Scorecard fields stay informational. `UNBASELINED_TESTS` fails the check.

## `pawl guard --json` (also `.pawl/last-guard.json`)

| Field | Meaning |
| --- | --- |
| `base` | The base ref and merge base |
| `approved` | Boolean: an approval applies to this commit. With `source` `agent`, findings outside an agent's authority still block |
| `error` | Present when `status` is `error` |
| `error_code` | On guard errors: stable typed code when available, otherwise null; migration errors use `REPLAY_MIGRATION_INVALID` |
| `findings` | List of `{rule, severity, path, message, fix, ids}`; severity is `block`, `warn`, `info`, or `approved`. `fix` is the command or step that clears the finding |
| `scorecard` | Point-in-time rows. Does not affect the verdict. `findings` is `{rule, severity, path}` in the same order. `approval_source` and `approval_sha` copy `approval`, or are null |

Finding rules (stable):

`PROTECTED_CHANGED`, `SPEC_AUTHORITY_CHANGED`, `SPEC_AUTHORITY_MOVED`, `BASELINE_LOOSENED`,
`BASELINE_TIGHTENED`, `DEBT_LOG_REWRITTEN`, `DEBT_LOG_CHANGED`,
`TEST_DELETED`, `TEST_MODIFIED`, `TEST_EXECUTION_CHANGED`, `SKIP_ADDED`, `TEST_SHADOWED`,
`HOOK_TAMPER`, `TEST_CONFIG_CHANGED`, `SUSPICIOUS_CODE`,
`ESCALATION_OPEN`, `ESCALATION_RESOLVED`,
`TESTS_WEAKENED_REPLAY`, `REPLAY_PASSED`, `REPLAY_SKIPPED`,
`WORKFLOW_BYPASS`, `APPROVAL_REJECTED`, `REVIEW_POLICY_CHANGED`,
`REPLAY_MIGRATION_APPLIED`.

`TEST_EXECUTION_CHANGED` requires review when an existing test's executable
structure changes outside the narrow safe-addition policy. Every modified
existing test enters replay, including additions. Shared configuration changes
require full replay. Missing replay evidence is an error, not a skipped success.
Approval cannot clear `TESTS_WEAKENED_REPLAY` or an open escalation. The local
`--approved` override is rejected in CI.

`REPLAY_MIGRATION_APPLIED` records the reviewer, exact commit and test IDs for
independently approved assertion replacements applied to original test source.
Full replay still executes and all failures still block. See
[the migration contract](../specs/005-promotion-hardening/replay-migration.md).

## `pawl review verify`

`{schema_version, tool, kind: "review", status, exit_code, head, label,
problems}`. `status` is `approved` or `not_needed` (exit 0), or `rejected` or
`owner` (exit 1). `label` is set only when `approved`. See [REVIEW.md](REVIEW.md).

## `pawl update --json`

| Field | Meaning |
| --- | --- |
| `status` | `written`, `unchanged`, `refused`, or `error` |
| `loosened`, `tightened` | Lists of change descriptions |
| `order_dependent` | `{suite: [test_id, ...]}` |
| `message`, `error` | Human-readable text |

## `pawl report --format json`

`{schema_version, tool, version, kind: "report", status, exit_code,
worst_exit_code, reports}`, where `reports` holds the last check and guard
documents as written. `status` and `worst_exit_code` describe the worst of
those reports; `exit_code` is what this command returned (0 without
`--exit-status`).

A guard that cannot establish the gate still writes a full guard document:
`status` `error`, `error` set, `approved` false, `approval` and
`approval_provenance` null, `config_source` empty, and no findings.

## Display safety

JSON retains exact evidence strings, including unusual test IDs and runner output.
Check and guard Markdown escape those fields for display. CLI output makes
terminal controls visible. Consumers must escape decoded JSON fields for their
own terminal, HTML or Markdown context; JSON escaping alone does not sanitize
a string after decoding. Display escaping never changes a gate verdict.

Check reports include `environment`: `mode`, `pass_env` (names only),
`sandbox: false`, and `disclosure`. It is empty if configuration could not be
resolved. Policy diagnostics do not include variable values; child-generated
output is still raw evidence and is not automatically secret-redacted.
Environment setup and cleanup errors use `ENV_SETUP_FAILED` and
`ENV_CLEANUP_FAILED`; invalid policy uses `INVALID_EXECUTION_POLICY`.

## Doctor diagnostics

`pawl doctor --json` uses `doctor_schema_version: 1`. Fields include `scope`,
`generated_at`, `readiness`, `exit_code`, `checks`, and `limitation`. Each check
includes `id`, `status`, `severity`, `required`, `message`, `evidence_source`,
`observed_at`, and `remediation`. Status is pass/fail/unknown/not_applicable.
Only required checks decide readiness: fail gives not_ready/1, otherwise unknown
gives unknown/2, otherwise ready/0. The scope must accompany any readiness claim.
No doctor report is written to disk. See [doctor scope](DOCTOR.md).

Online doctor checks use `github.*` for API observations and `ci.*` for required
controls. A successful API read is not a control PASS. Observations include
the explicit target and branch SHA; raw API responses and credentials are not
returned. Unsupported controls remain UNKNOWN, even if other settings pass.
