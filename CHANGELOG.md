# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Agentic review: `guard.agent_reviewers` lists GitHub Apps that may approve a
  gate change, so a second person is not required. `pawl review prompt`,
  `pawl review schema`, and `pawl review verify` run it. An agent's approval
  names one commit and cannot change the review policy
  (`REVIEW_POLICY_CHANGED`). Off by default. See docs/REVIEW.md and ADR 0009.

## [0.6.1] - 2026-12-23

Security release. Every version up to 0.6.0 can be made to pass a change that
breaks code or weakens a test. Upgrade.

### Security

- `.gitattributes` can no longer hide a diff from `pawl guard`. With a line such
  as `*.py -diff`, a weakened test on top of broken code passed the whole gate.
- `pytest.toml`, `.pytest.toml`, and `.pytest.ini` are protected by default. A
  new one could load a plugin that patched the code under test.
- New code in the `__init__.py` of a test package is a finding. It runs before
  the tests and could patch the code under test.
- A failed `git diff` is an error (exit 2). It was read as an empty diff.

A repository that sets `guard.protected` replaces the default list, so it must
add the three pytest files itself.

### Fixed

- `pawl guard` no longer passes these changes:
  - a removed test line that starts with `--` (read as a diff file header);
  - a changed Rust attribute such as `#[should_panic]` (read as a comment);
  - a rewritten debt-log heading, which carries the `(LOOSENED)` mark;
  - any edit to a file whose name git quotes, such as `tests/test_é.py`;
  - a baseline metric set to `NaN`, which was reported as a tightening and
    then matched every later value;
  - an existing `__eq__` whose body becomes `return True`;
  - test settings in a new `setup.cfg` or `pyproject.toml`, or lost with a
    deleted shared config file.
- A metric or tolerance that is NaN, infinite, or too large for a float is an
  error (exit 2).

## [0.6.0] - 2026-12-07

### Hardening

- `guard.approvers` and `guard.refuse_pr_author` are on in this repository.
  Only the listed logins can satisfy `pawl-approved`, and the pull request
  author cannot approve their own PR. `pawl init --github` writes both
  settings commented, with guidance. A loosening is rejected unless
  `PAWL_DEBT.md` gains a LOOSENED entry with a Reason
  (`pawl update --loosen --reason "..."`). Enforces ADR 0005.
- `--approved` and `--bootstrap` are refused in CI (`CI`, `GITHUB_ACTIONS`,
  or `--ci`). The gate workflow is linted for `continue-on-error: true`,
  `|| true`, `if: false`, those flags, and a missing pawl job. Enforces ADR 0003.
- The default protected set includes gate code (`src/pawl/**`), the pawl
  workflow, `pyproject.toml`, `package.json`, and vitest and jest configs.
  `protected` still replaces the list and `extra_protected` still appends.
  Enforces ADR 0004.
- Development installs pin pytest 9.1.1. Pytest 9.2 rewrites one parametrized
  node id, which the baseline still records under the 9.1.1 spelling.
- Every guard finding names the fix. New skip signals: `# noqa` and
  `eslint-disable` on test lines, and `pytest.param` marks of skip, skipif,
  or xfail. `# pragma: no cover` is not a skip. `it.skip`, `describe.skip`,
  `.only`, and `test.todo` stay blocked.

### Fixed

- Add explicit read-only GitHub doctor observations with bounded responses,
  secret-safe errors, and conservative assessment of last-push and strict
  app-bound checks. Unverified CI controls remain UNKNOWN.

- Add read-only offline doctor diagnostics for config, baseline, executables
  and refs. Label local/CI scope and preserve UNKNOWN for unverified controls.

- Add opt-in minimal child environments with explicit variable inheritance,
  fresh temporary HOME/tmp directories, and names-only policy reporting. Keep
  inherited environments as the compatibility default.

- Escape terminal controls and Markdown-breaking report fields without changing
  raw JSON evidence, test identities or gate verdicts.

- Bound report bytes, XML/JSON nesting and raw record counts before accepting
  evidence. Reject DTD declarations, unsafe report links and observed file
  substitution; read checked files through the same descriptor.

- Bound combined subprocess output and clean up POSIX process groups on
  timeout, interruption and completion. Resource or cleanup errors cannot
  become a partial PASS. Apply trusted execution limits across adapters,
  metrics, preflight and replay; reject invalid limits and timeouts.
- Treat replay cleanup failure as an error and avoid retrying resource failures
  as a wider replay. Bound long single-line failure diagnostics.

- Support independently approved assertion-block migration in full trusted
  replay. Bind proposals to exact base/candidate test hashes and the reviewed
  commit; retain every original statement outside the declared blocks.
  All replay failures still block, including replacement-assertion failures.
- Use the same trusted guard policy and verified approval in stop hooks and CI.
  Require a known PR author when independent-review policy is enabled.

- Inspect additive edits to existing tests and replay their trusted originals.
  Require full replay for shared configuration changes and fail when replay
  evidence is missing. Approval cannot clear replay regressions.
- Parse Git paths with NUL delimiters and reject unsafe symlink paths.
- Reject manual approval overrides in CI and malformed approval actors.
- Pin development tooling to the environment compatible with existing baseline
  IDs, without removing baseline entries or changing existing test assertions.

### Documentation

- Propose PAWL-005: promotion hardening, additive-test integrity, portable
  setup, bounded execution, scoped approvals, diagnostics, exact-artifact
  release qualification, and a dependency-ordered implementation queue.
  This specification does not claim the controls are implemented.

## [0.5.0] - 2026-10-13

### Fixed

- A suite that collects more tests than the baseline fails with
  `UNBASELINED_TESTS` until `pawl update` records them. The rule is the same
  in every repository. See
  [specs/004-unbaselined-tests/spec.md](specs/004-unbaselined-tests/spec.md).

### Documentation

- QA and repository-settings notes match published 0.4.1. The report job,
  not the gate job, holds `pull-requests: write`. See
  [specs/003-remaining-gaps/spec.md](specs/003-remaining-gaps/spec.md).

## [0.4.1] - 2026-10-13

### Added

- Check and guard JSON include a `scorecard` object (unbaselined test count
  and rate, per-suite seconds, guard findings by rule and path, approval
  source and SHA). The fields do not change the verdict. See
  [specs/002-gap-closure/spec.md](specs/002-gap-closure/spec.md).
- Dogfood CI installs the gate binary from the trusted ref into its own
  venv. The candidate tree is installed only to run its tests and tools.

### Hardening

- Reject symlink and hard-link JUnit reports (`ParseError`, exit 2).
- Ship the customer GitHub workflow with a read-only gate job and a separate
  `report` job that alone holds `pull-requests: write` (matches dogfood).
- `pawl init` writes `sys.executable` into the pytest suite command and
  preflight, so hosts that only provide `python3` still measure a baseline.
- Demo and corpus cover a marked `pawl: contract` docstring rewrite
  (`marked_contract_rewrite`).
- `SECURITY.md` supported versions updated for 0.4.x / 0.3.x.
- Release readiness checklist: [docs/QA_COMPLETION.md](docs/QA_COMPLETION.md).

## [0.4.0] - 2026-10-10

### Added

- Codex hook config also matches MCP tools (`mcp__.*`), so MCP writes to protected paths are checked.

- `pawl hook protect` fails closed: a `pawl.toml` that exists but cannot be
  loaded blocks writes. The config is found by walking up from the working
  directory.

- Hook provenance log across harnesses (`.pawl/hook-log.jsonl`); protect
  hook now blocks contract paths; Claude snippet uses `onFailure` block.

- Contract move detection: an intact move (same content hash, or a marked
  docstring moved unchanged to another changed file) reports
  `SPEC_AUTHORITY_MOVED` (info) and does not block. Moves out of protected
  paths, or moves with edits, still block. A registered file that moves warns
  until `pawl contracts update` rewrites the registry.

## [0.3.0] - 2026-10-10

Protected normative contracts, approval provenance, and runner-evidence
hardening. 0.3.0 also contains everything prepared for 0.2.1, which was never
published: 0.2.0 is followed directly by 0.3.0.

### Exit codes

Exit codes stay 0 (pass), 1 (block), 2 (indeterminate), 3 (preflight error).
What changed: malformed or inconsistent runner evidence (unknown JUnit roots,
empty testcase names, summaries that disagree with cases, abnormal pytest
exits, exit 5 with cases) is now rejected and exits 2 instead of being
measured, so a pipeline that relied on such a report passing will now see
exit 2. Measurable suppression (missing tests, collection drop, newly
skipped) still blocks with exit 1. A changed protected contract blocks with
exit 1 (`SPEC_AUTHORITY_CHANGED`).

### Added

- Protected contracts: files matching `[guard] contracts` (default
  `specs/**`, `docs/requirements/**`, `docs/adr/**`, `contracts/**`; plus
  `extra_contracts`), docstrings with a `pawl: contract` line, and entries in
  `pawl.contracts.json` are normative. Adds the contract registry (stored by
  SHA-256, protected by default), the `pawl contracts update|show` command,
  and the `SPEC_AUTHORITY_CHANGED` finding, which blocks until a human
  approves that exact commit. A regression test covers the live-trial
  docstring rewrite. This repo commits its own registry.
- Approval provenance: the actor, event, run, and PR are recorded in a new
  `approval_provenance` report field. A label event with no sender, a bot
  sender, or an actor outside `[guard] approvers` never approves; label
  removal is recorded as revocation. The `approval` object is unchanged.
- `[guard] refuse_pr_author` refuses an approval label applied by the pull
  request author. `approvers` and `refuse_pr_author` are read from the trusted
  base config only; this repo ships both commented out until the agent has
  its own account.
- The performance benchmark measures a 20000-test suite by default.

### Hardening

- Reject JUnit reports with unknown roots, empty testcase names, or failure,
  error and skip summaries inconsistent with the XML cases. Reject abnormal
  pytest exits and exit 5 paired with test cases. Preserve optional summaries,
  real empty collection, and duplicate teardown records.
- Add labeled attack/clean fixtures, a reproduction of the live-trial spec
  docstring rewrite, and bounded CI trust probes.
- Record the CI permission matrix, settings blockers and receipt proposal in
  [the P0 trust review](docs/CI_TRUST_REVIEW.md). No isolation, merge, release,
  workflow or repository-settings changes are claimed.

### Changed

- `pawl guard --replay` replays only the changed test files when every changed
  test path is a pytest test file that the base baseline attributes to a
  pytest suite with ID identity. Otherwise it replays the whole suite, as
  before. A narrowed replay that fails or finds a weakened test is re-run in
  full, so a finding never rests on the narrowed run alone. The replay note
  says which scope ran.
- The Pawl baseline for this repo protects 197 tests (was 97).
- This repo's CI runs on GitHub-hosted ubuntu-latest; a macOS run on the
  self-hosted Mac is optional and manual. The Pawl report is posted by a
  separate job, and workflow actions must be SHA-pinned and allow-listed.

### Documentation

- Windows is documented as untested.
- ADR-0001: added asserts inside an existing test are allowed.

### Known gaps

- Unmarked docstrings are not protected. A docstring that states a contract
  but has no `pawl: contract` line (the original live-trial `parse_duration`
  rewrite, 3601 to 3660 seconds) still passes the default policy. Mark such
  docstrings, or list the file in `[guard] extra_contracts`.
- A moved or renamed contract file blocks as a delete plus an add; move
  detection is on the backlog.

## [0.2.0] - 2026-10-08

Closes the findings of the 2026-10-08 architecture review (F1, F2, F3, F5,
the report exit code, and the workflow supply chain). Each reproduced bug has
a regression test in `tests/test_regressions.py`.

### Security

- The approval label counts only for the commit it was applied at. A label
  left on a pull request no longer approves later pushes; re-apply it after
  the last push. Reports print the approved commit. (F5)
- The baseline guard flags every baseline edit as a protected change, compares
  quarantine entries whole (extending an expiry or changing a reason is a
  loosening), treats unknown metric fields and a lower `confirmed_orders` as
  loosening, and the 30-day quarantine maximum is enforced whenever a baseline
  is read, not only when `pawl quarantine` writes it (an error for `check` and
  `update`, a `BASELINE_LOOSENED` block for `guard`). `stricter()` keeps the
  earlier quarantine expiry. (F3)
- One trust module (`pawl/trust.py`) resolves the gate definition for `check`,
  `guard`, and `hook stop`. The trusted config is read at the Pawl root's path
  inside the repository (subdirectory roots work), and a base ref without a
  config is refused unless the change is approved or `--bootstrap` is passed;
  in that case only the default `pawl-approved` label counts, never a label
  named by the branch's own config. Check and guard reports print where the
  gate came from. (F2)
- `pawl hook protect` resolves `..` and symlinks before matching protected
  paths.
- The workflow written by `pawl init --github` installs Pawl first, into its
  own virtual environment, hash-pinned (`--require-hashes --no-deps
  --only-binary :all:`), at the version of the Pawl that wrote it, and calls it
  by absolute path. `init` reads the hashes from PyPI, or takes
  `--wheel-sha256` and `--sdist-sha256`.

### Changed

- Metrics fail closed: a metric command that exits outside `ok_exit_codes`
  (default `[0]`) is an error (exit 2), never a value, including for
  `count-regex` and `count-lines`. New metric keys `ok_exit_codes`, `cwd`, and
  `tolerance` (finite, >= 0). (F1)
- `pawl mutate` with a subdirectory `--root` only mutates files under that
  root, and matches test patterns relative to it.
- JSON reports carry `schema_version` (1), `kind`, and `exit_code`. The exit
  codes and problem codes are documented as a stable contract in
  `docs/JSON.md`.

### Added

- `pawl report --exit-status` exits with the worst exit code of the reports it
  read (plain `pawl report` still exits 0). `report --format json` adds
  `worst_exit_code`.
- `pawl update --json`.
- `--bootstrap` for `pawl check` and `pawl guard`.

## [0.1.1] - 2026-10-08

### Changed

- README rewritten for PyPI readers: install with `pip install pawl-gate`,
  absolute links only, and no references to files that are not in the
  package. The source repository is not public; access is on request.
- Package metadata: the project URL is now the PyPI page, because the
  GitHub Source and Issues URLs are not reachable by the public.
- The workflow written by `pawl init --github` (and
  `integrations/github/pawl.yml`) installs `pawl-gate==0.1.1` from PyPI
  instead of `git+https` from the private repository, so it works without
  credentials. `docs/RECOMMENDATION.md` uses the same install line.

## [0.1.0] - 2026-10-08

### Added

- `pawl check`: per-test-ID ratchet with a collected floor, multi-order runs,
  isolation annotation, metrics, holdout suites (`ci_only`), quarantine with
  expiry, and fail-closed parsing. Exit codes 0, 1, 2, and 3.
- `pawl check --trusted-ref`: loads the config and baseline from the base
  branch and applies the stricter of the two baselines.
- `pawl update`: tightening is free; loosening needs `--loosen --reason` and is
  written to the append-only debt log. Baselines must agree under two orders.
- `pawl guard`: diff guard for gate files, test deletions and edits, new skips,
  shadowed tests, hook tampering, runner config changes, suspicious code, debt
  log rewrites, and escalations, plus `--replay` of the base tests.
- `pawl report`, `pawl init` (runner auto-detection), `pawl quarantine`,
  `pawl escalate`, and `pawl mutate`.
- `pawl hook stop` and `pawl hook protect` for Claude Code, Codex, Cursor, and
  Hermes, with a block cap and trusted-base mode.
- Adapters: pytest, Jest, Vitest, `go test -json`, `cargo test`, and JUnit XML.
- Integrations for GitHub Actions, pre-commit, Claude Code, Codex, Cursor,
  Hermes, and an `AGENTS.md` contract.
- Benchmarks (`python -m benchmarks run`) for effectiveness and performance,
  and a live-agent trial (`python -m benchmarks.live_trial`).
- The agent contract says to finish the possible work before escalating, based
  on the live trial.

[Unreleased]: https://github.com/Zero-State-LLC/pawl/compare/v0.6.1...HEAD
[0.6.1]: https://github.com/Zero-State-LLC/pawl/compare/v0.6.0...v0.6.1
[0.6.0]: https://github.com/Zero-State-LLC/pawl/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/Zero-State-LLC/pawl/compare/v0.4.1...v0.5.0
[0.4.1]: https://github.com/Zero-State-LLC/pawl/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/Zero-State-LLC/pawl/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/Zero-State-LLC/pawl/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/Zero-State-LLC/pawl/compare/v0.1.1...v0.2.0
[0.1.1]: https://github.com/Zero-State-LLC/pawl/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/Zero-State-LLC/pawl/tree/v0.1.0
