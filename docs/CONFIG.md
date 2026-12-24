# Configuration reference

`pawl.toml` lives at the Pawl root: the repository root, or a subdirectory
passed with `--root`. With `--trusted-ref` or `--base`, the base config is
read from the same path (`pkg/pawl.toml` for `--root pkg`), and paths in
`baseline`, `debt_log`, `protected`, and `tests` are relative to the Pawl
root. Repository-wide paths such as `.github/workflows/**` also match from the
repository root. Unknown keys are errors.

## `[pawl]`

| Key | Default | Meaning |
| --- | --- | --- |
| `baseline` | `"pawl.baseline.json"` | Baseline path |
| `debt_log` | `"PAWL_DEBT.md"` | Append-only log of baseline changes |
| `lock_in_ci` | `true` | In CI, a baseline failure that now passes is `STALE_BASELINE` |
| `quarantine_max_days` | `30` | Longest allowed quarantine. Enforced whenever a baseline is read: an expiry further out than this from today is an error (`check`, `update`) or a guard block |

## `[[suite]]` (one or more)

| Key | Default | Meaning |
| --- | --- | --- |
| `name` | required | Suite name, used in the baseline |
| `adapter` | required | `pytest`, `jest`, `vitest`, `go`, `cargo`, or `junit` |
| `command` | required | List of strings, or one string split like a shell |
| `identity` | `"ids"` | `"ids"` tracks each test; `"count"` only counts failures and tests |
| `check_orders` | `1` | Orders run by `pawl check`. `pawl update` uses 2 for pytest or when `order_args` is set |
| `order_args` | `[]` | Extra argument lists, one per extra order, for adapters other than pytest (for example `[["-shuffle=on"]]` for Go) |
| `isolate_max` | `10` | Failed tests re-run alone for the annotation (pytest and Go) |
| `timeout` | `3600` | Seconds |
| `junit_path` | none | Required for `adapter = "junit"`: where the runner writes JUnit XML |
| `ci_only` | `false` | Run only in CI (`--ci` or `CI=true`). Use for holdouts and slow suites |
| `cwd` | `"."` | Working directory relative to the root |

A collected count above the baseline is `UNBASELINED_TESTS` on every check,
local and CI. `pawl update` records the new tests. With `identity = "ids"`
the problem lists collected ids absent from the baseline. With
`identity = "count"` it names the count delta. `lock_in_ci` still applies
only to fixed failures and improved metrics.

Adapter notes:

- `pytest`: Pawl adds `--junitxml`, `-o junit_family=xunit1`, `--rootdir`, and
  `-p no:cacheprovider`. Extra orders (reverse, then seeded random) come from a
  small plugin Pawl loads only for those runs; `order_args` is not needed.
- `jest`, `vitest`: Pawl adds `--json` and `--outputFile` (Jest) or
  `--reporter=json` (Vitest).
- `go`: Pawl adds `-json`. For a second order set
  `order_args = [["-shuffle=on"]]`.
- `cargo`: parsed from `cargo test` output and reconciled with the summary.
- `junit`: any runner that writes JUnit XML to `junit_path`.

## `[[metric]]` (optional)

| Key | Meaning |
| --- | --- |
| `name` | Metric name |
| `command` | Command to run |
| `direction` | `"down"` (lower is better) or `"up"` |
| `extract` | `count-lines`, `count-regex:<re>`, `regex:<re with one group>`, or `json:<dotted.path>` (append `.length()` to count a list) |
| `ok_exit_codes` | Exit codes that mean the command ran. Default `[0]`. Any other exit code is an error (exit 2), never a value |
| `cwd` | Working directory relative to the root. Default `"."` |
| `tolerance` | Differences up to this amount count as unchanged: no `METRIC_REGRESSION`, no `STALE_BASELINE`, and `pawl update` keeps the recorded value. Default `0` |
| `timeout`, `ci_only` | As for suites |

The metric fails closed:

- The command must exit with one of `ok_exit_codes`. A linter that exits
  non-zero when it finds problems needs `ok_exit_codes = [0, 1]` or its own
  "exit zero" flag (for example `ruff check --exit-zero`). A crash or a
  configuration error usually exits with another code and stops the gate.
- `regex:` and `json:` are errors when nothing matches.
- `count-lines` and `count-regex:` read output with no matching lines as 0.
  That is why the exit code check matters: without it, a crashed tool reads
  as "0 findings", which looks like an improvement.

## `[preflight]` (optional)

| Key | Meaning |
| --- | --- |
| `python` | Interpreter to probe (default `python`) |
| `imports` | List of `{ module = "...", expect_under = "..." }`: the module must import from under that path |
| `commands` | Commands that must exit 0 before tests run |

## `[guard]` (optional)

| Key | Default | Meaning |
| --- | --- | --- |
| `protected` | see below | Glob patterns for gate files (replaces the default) |
| `extra_protected` | `[]` | Added to the default list |
| `tests` | see below | Glob patterns for test files |
| `approval_label` | `"pawl-approved"` | PR label that marks a gate change as human-approved |
| `approvers` | `[]` | GitHub logins allowed to approve with the label. When this list is non-empty, only those logins can satisfy the label. Read from the trusted base config only |
| `refuse_pr_author` | `false` | When true, the pull request author can never approve their own PR, including when that login is in `approvers`. Read from the trusted base config only |
| `agent_reviewers` | `[]` | GitHub App logins that may approve as an independent reviewer. See [REVIEW.md](REVIEW.md). Read from the trusted base config only |
| `owner_only` | `[]` | More paths an agent reviewer may not approve. Added to `pawl*.yml` workflows and CODEOWNERS, which are always included |
| `fail_on_suspicious` | `false` | Turn suspicious-code warnings into blocks |
| `contracts` | `specs/**`, `docs/requirements/**`, `docs/adr/**`, `contracts/**` | Glob patterns for protected contract files |
| `extra_contracts` | `[]` | Added to the contract list |

Default protected: `pawl.toml`, `pawl.baseline.json`, `pawl.contracts.json`,
`.github/workflows/**`, `.github/workflows/pawl.yml`, `.github/CODEOWNERS`,
`CODEOWNERS`, `src/pawl/**`, `**/conftest.py`, `pytest.ini`, `**/pytest.ini`,
`**/.pytest.ini`, `**/pytest.toml`, `**/.pytest.toml`,
`pyproject.toml`, `**/pyproject.toml`, `package.json`, `**/package.json`,
`vitest.config.*`, `**/vitest.config.*`, `jest.config.*`, `**/jest.config.*`,
`tox.ini`, `**/sitecustomize.py`, `**/usercustomize.py`, `**/*.pth`,
`.pawl/hooks/**`. `pyproject.toml` and `package.json` are in the set because
they hold `[tool.pytest]` and the `test` script. Set `protected` to replace
the list, or `extra_protected` to append. `pawl init` writes detected runner
files into `extra_protected`. `pawl init --github` also leaves `approvers`
and `refuse_pr_author` commented, with guidance.

An approval that loosens the baseline counts only when the same change appends
a LOOSENED entry with a `- Reason:` line to the debt log. `pawl update
--loosen --reason "..."` writes that line. `--approved` and `--bootstrap`
are errors when `CI` or `GITHUB_ACTIONS` is set, and when `--ci` is passed.

Default tests: `tests/**`, `test/**`, `**/test_*.py`, `**/*_test.py`,
`**/*_test.go`, `**/*.test.[jt]s(x)`, `**/*.spec.[jt]s(x)`, `**/__tests__/**`.

Protected contracts: files matching `contracts`, Python docstrings with a
line starting `pawl: contract`, and files recorded in `pawl.contracts.json`
(written by `pawl contracts update`, protected by default) are normative.
Any change reports `SPEC_AUTHORITY_CHANGED` (block), which only a human
approval bound to that commit clears: the approval label applied at that
commit, or `--approved`. Ordinary comments and docstrings without the
marker are not affected.

A contract moved intact (same content hash, new path still matching
contracts; or a marked docstring moved with the same qualname and text to
another changed file) is reported as `SPEC_AUTHORITY_MOVED` (info) and does
not block. Moving a contract out of the protected paths, or moving and
editing it, still blocks. A registered file that moves reports a
`SPEC_AUTHORITY_MOVED` warning until `pawl contracts update` rewrites the
registry.

## `[execution]`

| Key | Default | Meaning |
| --- | --- | --- |
| `max_output_bytes` | `8388608` | Combined raw stdout/stderr budget per command; integer 65536..67108864 |
| `terminate_grace_seconds` | `5` | POSIX termination grace before force-kill; finite number 0..30 |

Defaults apply to existing configurations. Exceeding a limit is an error, not
truncated success. Booleans, invalid ranges and nonfinite durations are refused.
Limits apply to suites, metrics, preflight and replay, using trusted base policy
when requested. A command runs with noninteractive stdin and inherits
environment variables by default. Native Windows is unqualified and rejected by the
bounded runner. Linux is the verified platform for this implementation.

Per-suite budget overrides remain pending.
Report parser limits are documented below. See
[bounded execution](../specs/005-promotion-hardening/bounded-runner.md) for
process-group cleanup behavior, typed errors and the isolation limits.

## Exit codes

See [JSON.md](JSON.md) for the full machine-readable contract.

| Code | Meaning |
| --- | --- |
| 0 | Pass |
| 1 | Regression or tampering found |
| 2 | Could not measure (fail closed) |
| 3 | Preflight failed: fix the environment |

Report parsing also uses `[execution]`:

| Key | Default | Allowed range |
| --- | --- | --- |
| `max_report_bytes` | 16777216 | 65536 to 268435456 bytes |
| `max_test_records` | 200000 | 1 to 1000000 |
| `max_parse_depth` | 128 | 8 to 256 |

Limits apply before deduplication. Go counts all JSON events, including output
and lifecycle events. Jest counts assertions, with at least one record per suite.
XML also limits total elements to eight times the record limit plus 1024.
DTD declarations are rejected. Report paths cannot traverse symlink directories;
report files must be regular files with one link. A single verified descriptor
is used for size checks and reading. File metadata changes during reading fail.
These controls bound parsing; they do not authenticate same-user report contents.

## Child environment policy

```toml
[execution]
environment = "minimal"
pass_env = ["CARGO_HOME", "RUSTUP_HOME"]
```

`environment` accepts `inherit` (default) or `minimal`. Minimal mode uses the
launcher's PATH, C locale, fresh temporary HOME/tmp directories, trusted test-order
variables, and exact `pass_env` names. It applies to suites, metrics, preflight
and replay. Missing allowed variables stay absent. HOME, TMPDIR, TMP, TEMP and
PAWL_TEST_ORDER cannot be listed. Names must be unique ASCII identifiers, with
at most 256 names of at most 256 characters each. There are no wildcard entries.

Ambient PYTHONPATH, loader settings, Git settings and credentials are excluded
unless explicitly listed. Allowing a variable gives candidate commands its value.
The example permits access to the launcher's Rust toolchain directories; it does
not copy or isolate them. Existing configurations keep inherited behavior.

This is defense in depth, not a sandbox or secret-redaction feature. A process
with host access can still read files and inspect other processes. Pawl's own Git
subprocesses are outside this policy. See [scope and tests](../specs/005-promotion-hardening/minimal-environment.md).
