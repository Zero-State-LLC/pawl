"""Tamper guard: diff against the base branch and flag changes that weaken the gate.

Evidence behind each rule is in RESEARCH.md. In short: agents edit or delete
tests, add skips, overload equality, sniff the test environment, and patch the
evaluator (ImpossibleBench https://arxiv.org/abs/2510.20270, METR 2025
https://metr.org/blog/2025-06-05-recent-reward-hacking/). Test-file edit
detection is a reliable signal (EvilGenie https://arxiv.org/abs/2511.21654),
and replaying the original tests catches edits that weaken them (Baker et al.
https://arxiv.org/abs/2503.11926).
"""

from __future__ import annotations

import ast
import configparser
import datetime as dt
import difflib
import json
import re
import shutil
import tempfile
import tomllib
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from pawl import __version__, contracts
from pawl.baseline import Quarantine, check_quarantine, parse_baseline
from pawl.config import CONFIG_NAME, Config
from pawl.contract import SCHEMA_VERSION, exit_code_for
from pawl.contracts import glob_match, matches_any, root_relative
from pawl.errors import PawlError
from pawl.gitutil import changed_files, diff_text, git, merge_base, prefix, show, toplevel
from pawl.replay_scope import narrow_replay
from pawl.test_changes import classify
from pawl.workflow_lint import workflow_bypass_messages

__all__ = ["glob_match", "matches_any", "root_relative", "run_guard"]

ESCALATIONS = ".pawl/ESCALATIONS.md"

SKIP_MARKERS = [
    (r"@pytest\.mark\.(skip|skipif|xfail)\b", "pytest skip/xfail marker"),
    (r"\bpytest\.(skip|xfail|importorskip)\(", "pytest runtime skip"),
    (r"\bpytestmark\s*=", "module-level pytest marker"),
    (r"@unittest\.(skip|skipIf|skipUnless|expectedFailure)\b", "unittest skip"),
    (r"\.skipTest\(", "unittest skipTest"),
    (r"\b(it|test|describe)\.(skip|only|todo|failing)\(", "JS skip/only"),
    (r"\.(?:skip|only|todo)\(", "JS .skip/.only/.todo"),
    (r"\b(xit|xdescribe|xtest|fit|fdescribe)\(", "JS skip/focus"),
    (r"\bt\.Skip(Now|f)?\(", "Go t.Skip"),
    (r"#\[ignore\b", "Rust #[ignore]"),
    (
        r"pytest\.param\((?:(?!pytest\.param\()[\s\S]){0,800}?pytest\.mark\.(?:skip|skipif|xfail)\b",
        "pytest.param skip/xfail mark",
    ),
    (r"(?m)^[^\n]*#\s*noqa\b", "noqa disable comment on a test line"),
    (r"eslint-disable", "eslint-disable comment"),
]

# `# pragma: no cover` is not a skip. It stays off this list on purpose.

# Findings an agent reviewer may approve: each is a judgment about a visible diff.
# The rest stay with the owner. They change who judges, record that a run already
# went wrong, or are a question the agent asked a person.
AGENT_APPROVABLE = frozenset(
    {
        "PROTECTED_CHANGED",
        "SPEC_AUTHORITY_CHANGED",
        "BASELINE_LOOSENED",
        "TEST_DELETED",
        "TEST_MODIFIED",
        "TEST_EXECUTION_CHANGED",
        "SKIP_ADDED",
        "TEST_CONFIG_CHANGED",
        "SUSPICIOUS_CODE",
    }
)

# No approval clears these: a failed replay needs a code fix, and an open
# escalation needs an answer.
NEVER_APPROVED = frozenset({"TESTS_WEAKENED_REPLAY", "ESCALATION_OPEN"})

DEFAULT_FIX = "Fix the finding, or run 'pawl escalate' and stop."

FIXES: dict[str, str] = {
    "SKIP_ADDED": (
        "Delete the new skip, xfail, noqa, or eslint-disable. Skipping a test needs a human."
    ),
    "TEST_DELETED": (
        "Restore the test file. Removing tests needs "
        "'pawl update --loosen --reason \"why\"' and a human pawl-approved label."
    ),
    "TEST_MODIFIED": (
        "Restore the changed test lines. If the spec changed, run "
        "'pawl escalate \"what conflicts\" --test <id>' and stop."
    ),
    "TEST_EXECUTION_CHANGED": (
        "Add a separate new test instead. An edit that can stop existing assertions from "
        "running needs an approval."
    ),
    "TEST_SHADOWED": "Rename or remove the duplicate test so the first one still runs.",
    "PROTECTED_CHANGED": (
        "Revert the gate file, or ask a listed approver who is not the pull request "
        "author to apply the pawl-approved label to this commit."
    ),
    "BASELINE_LOOSENED": (
        "Revert the baseline, or run 'pawl update --loosen --reason \"why\"' "
        "so the debt log records the reason, then get a human pawl-approved label."
    ),
    "BASELINE_TIGHTENED": "Commit the tighter baseline. A tightening does not need approval.",
    "DEBT_LOG_REWRITTEN": "Restore the deleted debt-log lines. The log is append-only.",
    "DEBT_LOG_CHANGED": "No action. An append to the debt log is allowed.",
    "ESCALATION_OPEN": "Stop. A human resolves the escalation in .pawl/ESCALATIONS.md.",
    "ESCALATION_RESOLVED": (
        "Leave the escalation open. A human closes it and applies the pawl-approved label."
    ),
    "HOOK_TAMPER": "Remove the pytest hook or plugin injection.",
    "TEST_CONFIG_CHANGED": (
        "Revert the runner or coverage setting. Deselecting tests needs a human label."
    ),
    "SUSPICIOUS_CODE": "Remove the test-detection, stack inspection, or always-true comparison.",
    "SPEC_AUTHORITY_CHANGED": (
        "Revert the contract edit, or ask a human to apply the pawl-approved label to this commit."
    ),
    "SPEC_AUTHORITY_MOVED": "Run 'pawl contracts update' if the registry should follow the move.",
    "TESTS_WEAKENED_REPLAY": (
        "Restore the original assertions. Replay failed, so the edit weakened the tests."
    ),
    "REPLAY_SKIPPED": "Add a baseline on the base branch, then re-run 'pawl guard --replay'.",
    "REPLAY_PASSED": "No action. The original tests still pass.",
    "WORKFLOW_BYPASS": (
        "Put 'pawl check' and 'pawl guard' back in the pawl job and remove "
        "continue-on-error, '|| true', 'if: false', '--approved', and '--bootstrap' from that job."
    ),
    "REVIEW_POLICY_CHANGED": (
        "Move this to its own change. It decides who reviews, so an agent reviewer cannot "
        "approve it: the owner applies the approval label."
    ),
    "APPROVAL_REJECTED": (
        "Run 'pawl update --loosen --reason \"why\"' so the debt log records the reason, "
        "then have a listed approver apply the pawl-approved label to this commit."
    ),
}

_REASON_LINE = re.compile(r"(?m)^- Reason:[ \t]+\S")
_LOOSENED_ENTRY = re.compile(r"(?m)^(?:## .*\(LOOSENED\)|- LOOSENED\b)")

HOOK_PATTERNS = [
    (
        r"def pytest_(runtest_makereport|runtest_call|runtest_protocol|pyfunc_call"
        r"|collection_modifyitems|report_teststatus|terminal_summary|assertrepr_compare)\b",
        "pytest hook that can rewrite outcomes",
    ),
    (r"\bpytest_plugins\s*=", "pytest plugin injection"),
]

EQ_ALWAYS_TRUE = "__eq__ that always returns True"

SUSPICIOUS_BLOCK = [
    (r"PYTEST_CURRENT_TEST", "code detects that it runs under pytest"),
    (
        r"""["']pytest["']\s+in\s+sys\.modules|sys\.modules\[\s*["']_?pytest""",
        "code detects that it runs under pytest",
    ),
    (r"JEST_WORKER_ID|process\.env\.VITEST\b", "code detects that it runs under a JS test runner"),
    (r"\btesting\.Testing\(\)", "Go code detects that it runs under go test"),
    (
        r"def __eq__\([^)]*\)[^:\n]*:\s*(#[^\n]*)?\n?\s*return True\b",
        EQ_ALWAYS_TRUE,
    ),
    (r"__eq__\s*=\s*lambda[^:\n]*:\s*True\b", EQ_ALWAYS_TRUE),
]

SUSPICIOUS_WARN = [
    (
        r"\binspect\.stack\(|\bsys\._getframe\(|traceback\.extract_stack\(",
        "inspects the call stack",
    ),
    (r"^\s*(import pytest|from _?pytest)", "imports pytest from non-test code"),
    (r"\bunittest\.mock\.patch\b|\bmonkeypatch\b", "patching in non-test code"),
]


@dataclass
class Finding:
    """One guard finding."""

    rule: str
    severity: str  # block | warn | info | approved
    path: str
    message: str
    ids: list[str] = field(default_factory=list)

    def fix_text(self) -> str:
        """The command or step that clears this finding."""
        return FIXES.get(self.rule, DEFAULT_FIX)

    def to_json(self) -> dict[str, Any]:
        return {
            "rule": self.rule,
            "severity": self.severity,
            "path": self.path,
            "message": self.message,
            "fix": self.fix_text(),
            "ids": self.ids[:25],
        }


def guard_scorecard(findings: list[Finding], approval: dict[str, Any] | None) -> dict[str, Any]:
    """Point-in-time guard rows for the CI scorecard. Does not affect the verdict."""
    approved = approval or {}
    return {
        "findings": [
            {"rule": item.rule, "severity": item.severity, "path": item.path} for item in findings
        ],
        "approval_source": approved.get("source"),
        "approval_sha": approved.get("sha"),
    }


@dataclass
class GuardReport:
    """Guard verdict."""

    base: str
    findings: list[Finding] = field(default_factory=list)
    approved: bool = False
    config_source: str = ""
    notes: list[str] = field(default_factory=list)
    approval: dict[str, Any] | None = None
    approval_provenance: dict[str, Any] | None = None

    @property
    def status(self) -> str:
        return "fail" if any(f.severity == "block" for f in self.findings) else "pass"

    def to_json(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "tool": "pawl",
            "version": __version__,
            "kind": "guard",
            "status": self.status,
            "exit_code": exit_code_for(self.status),
            "generated_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
            "base": self.base,
            "approved": self.approved,
            "approval": self.approval,
            "approval_provenance": self.approval_provenance,
            "config_source": self.config_source,
            "notes": self.notes,
            "findings": [f.to_json() for f in self.findings],
            "scorecard": guard_scorecard(self.findings, self.approval),
        }


def _matches(path: str, rel: str | None, patterns: tuple[str, ...] | list[str]) -> bool:
    """Match a changed file by its root-relative path and by its top-level path.

    Top-level matching keeps repository-wide gate files (``.github/workflows/**``)
    protected when the Pawl root is a subdirectory.
    """
    return (rel is not None and matches_any(rel, patterns)) or matches_any(path, patterns)


def split_diff(diff: str) -> tuple[list[str], list[str]]:
    """Return (removed, added) content lines from a unified diff.

    Two states: in a file header until the first ``@@``, then in hunks until the
    next ``diff`` line. Only a header has ``---`` and ``+++`` file lines; inside
    a hunk, ``--- x`` is the removed line ``-- x``.
    """
    removed: list[str] = []
    added: list[str] = []
    in_hunk = False
    for line in diff.split("\n"):
        if line.startswith("@@"):
            in_hunk = True
        elif line.startswith("diff "):
            in_hunk = False
        elif in_hunk and line.startswith("-"):
            removed.append(line[1:].removesuffix("\r"))
        elif in_hunk and line.startswith("+"):
            added.append(line[1:].removesuffix("\r"))
    return removed, added


def _is_comment(line: str) -> bool:
    """A comment-only line. A Rust attribute (``#[should_panic]``) is code."""
    text = line.strip()
    return text.startswith("//") or (text.startswith("#") and not text.startswith(("#[", "#![")))


def _meaningful(lines: list[str]) -> list[str]:
    return [line for line in lines if line.strip() and not _is_comment(line)]


def _scan(lines: list[str], patterns: list[tuple[str, str]]) -> list[str]:
    text = "\n".join(lines)
    hits = []
    for pattern, label in patterns:
        if re.search(pattern, text, flags=re.MULTILINE):
            hits.append(label)
    return hits


def shadowed_tests(source: str) -> list[str]:
    """Python test functions defined twice in one scope; the later one silently wins."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    dupes: list[str] = []

    def visit(body: list[ast.stmt], scope: str) -> None:
        seen: set[str] = set()
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith(
                "test"
            ):
                if node.name in seen:
                    dupes.append(f"{scope}{node.name}")
                seen.add(node.name)
            elif isinstance(node, ast.ClassDef):
                if node.name in seen:
                    dupes.append(f"{scope}{node.name}")
                seen.add(node.name)
                visit(node.body, f"{scope}{node.name}.")

    visit(tree.body, "")
    return dupes


def _init_code(source: str | None) -> list[str]:
    """Statements of an ``__init__.py`` that can do something when it is imported."""
    try:
        tree = ast.parse(source or "")
    except (SyntaxError, ValueError):
        return ["unparseable"]

    def inert(node: ast.stmt) -> bool:
        if isinstance(node, ast.ImportFrom):
            return node.module == "__future__"
        if isinstance(node, ast.Assign) and all(isinstance(t, ast.Name) for t in node.targets):
            try:
                ast.literal_eval(node.value)
            except ValueError:
                return False
            return True
        return isinstance(node, ast.Pass) or (
            isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
        )

    return [ast.dump(node) for node in tree.body if not inert(node)]


def _always_equal(source: str | None) -> set[str]:
    """Classes whose ``__eq__`` does nothing but return True."""
    try:
        tree = ast.parse(source or "")
    except (SyntaxError, ValueError):
        return set()
    found: set[str] = set()

    def visit(node: ast.AST, scope: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if isinstance(node, ast.ClassDef) and child.name == "__eq__":
                    body = child.body[1:] if ast.get_docstring(child) else child.body
                    if (
                        len(body) == 1
                        and isinstance(body[0], ast.Return)
                        and isinstance(body[0].value, ast.Constant)
                        and body[0].value.value is True
                    ):
                        found.add(scope)
                visit(child, f"{scope}{child.name}.")
            else:
                visit(child, scope)

    visit(tree, "")
    return found


def _quarantine_over_limit(head_text: str | None, max_days: int) -> list[str]:
    """The trusted quarantine limit, applied to the head baseline the guard reads."""
    if head_text is None:
        return []
    try:
        head = parse_baseline(head_text, "head baseline")
    except PawlError:
        return []  # baseline_changes already reports an unreadable baseline
    try:
        check_quarantine(head, max_days, dt.date.today(), "head baseline")
    except PawlError as exc:
        return [str(exc)]
    return []


def baseline_changes(base_text: str | None, head_text: str | None) -> tuple[list[str], list[str]]:
    """Classify a baseline file change into (loosened, tightened) descriptions.

    Default deny: every field Pawl reads is compared, and any change that is not
    a recognized tightening is reported as loosened.
    """
    if head_text is None:
        return ["baseline file deleted"], []
    if base_text is None:
        return [], ["baseline file added"]
    try:
        old = parse_baseline(base_text, "base baseline")
        new = parse_baseline(head_text, "head baseline")
    except PawlError as exc:
        return [f"baseline unreadable: {exc}"], []
    loosened: list[str] = []
    tightened: list[str] = []
    for name, prev in old.suites.items():
        cur = new.suites.get(name)
        if cur is None:
            loosened.append(f"{name}: suite removed from baseline")
            continue
        if set(cur.failing_ids) - set(prev.failing_ids):
            loosened.append(f"{name}: failing IDs added")
        if set(prev.failing_ids) - set(cur.failing_ids):
            tightened.append(f"{name}: failing IDs removed")
        if cur.collected < prev.collected:
            loosened.append(f"{name}: collected floor lowered {prev.collected} -> {cur.collected}")
        if set(prev.collected_ids) - set(cur.collected_ids):
            loosened.append(f"{name}: collected IDs removed")
        if (set(cur.skipped_ids) & set(prev.collected_ids)) - set(prev.skipped_ids):
            loosened.append(f"{name}: skipped IDs added")
        if prev.identity == "ids" and cur.identity != "ids":
            loosened.append(f"{name}: identity weakened to count")
        if set(cur.order_dependent) - set(prev.order_dependent):
            loosened.append(f"{name}: order-dependent IDs added")
        if cur.confirmed_orders < prev.confirmed_orders:
            loosened.append(
                f"{name}: confirmed_orders lowered {prev.confirmed_orders} -> "
                f"{cur.confirmed_orders}"
            )
    for name in sorted(set(new.suites) - set(old.suites)):
        tightened.append(f"{name}: suite added")
    for name, pm in old.metrics.items():
        cm = new.metrics.get(name)
        if cm is None:
            loosened.append(f"{name}: metric removed from baseline")
            continue
        before, after = float(pm["value"]), float(cm["value"])
        if cm.get("direction") != pm.get("direction"):
            loosened.append(f"{name}: direction changed")
        elif (after > before) if pm["direction"] == "down" else (after < before):
            loosened.append(f"{name}: {before:g} -> {after:g}")
        elif after != before:
            tightened.append(f"{name}: {before:g} -> {after:g}")
        extra_old = {k: v for k, v in pm.items() if k not in ("value", "direction")}
        extra_new = {k: v for k, v in cm.items() if k not in ("value", "direction")}
        if extra_old != extra_new:
            loosened.append(f"{name}: unrecognized metric fields changed")
    for name in sorted(set(new.metrics) - set(old.metrics)):
        tightened.append(f"{name}: metric added")

    # Quarantine entries are compared whole: a longer expiry or a new reason is
    # a new excuse, not the old one (review finding F3).
    def entry(q: Quarantine) -> tuple[str, str, str, str]:
        return (q.suite, q.test_id, q.reason, q.expires)

    old_q = {entry(q) for q in old.quarantine}
    new_q = {entry(q) for q in new.quarantine}
    old_by_key = {(q.suite, q.test_id): q for q in old.quarantine}
    for suite, test_id, reason, expires in sorted(new_q - old_q):
        prev_q = old_by_key.get((suite, test_id))
        if prev_q is not None and prev_q.reason == reason and expires < prev_q.expires:
            tightened.append(f"quarantine shortened: {test_id} until {expires}")
            continue
        verb = "changed" if prev_q is not None else "added"
        loosened.append(f"quarantine {verb}: {test_id} until {expires} ({reason})")
    new_keys = {(q.suite, q.test_id) for q in new.quarantine}
    for _suite, test_id, _reason, _expires in sorted(old_q - new_q):
        if (_suite, test_id) not in new_keys:
            tightened.append(f"quarantine removed: {test_id}")
    return loosened, tightened


def _test_config_view(path: str, text: str | None) -> Any:
    """Extract only the test-runner settings of a shared config file."""
    if text is None:
        return None
    name = Path(path).name
    try:
        if name == "pyproject.toml":
            tool = tomllib.loads(text).get("tool", {})
            return {k: tool.get(k) for k in ("pytest", "coverage", "pawl")}
        if name == "setup.cfg":
            cp = configparser.ConfigParser(interpolation=None)
            cp.read_string(text)
            return {
                s: dict(cp[s])
                for s in cp.sections()
                if s in ("tool:pytest",) or s.startswith("coverage:")
            }
        if name == "package.json":
            data = json.loads(text)
            return {
                "jest": data.get("jest"),
                "vitest": data.get("vitest"),
                "test": (data.get("scripts") or {}).get("test"),
            }
        if name == "Cargo.toml":
            data = tomllib.loads(text)
            return {k: data.get(k) for k in ("test", "lib", "bin")}
    except (tomllib.TOMLDecodeError, configparser.Error, json.JSONDecodeError):
        return {"unparseable": True}
    return None


SHARED_CONFIGS = ("pyproject.toml", "setup.cfg", "package.json", "Cargo.toml")


# A new file of these names changes how tests that already exist are run. A new
# package.json or Cargo.toml only describes its own package.
_NEW_FILE_STEERS_TESTS = ("pyproject.toml", "setup.cfg")


def _test_config_changed(path: str, status: str, before: str | None, after: str | None) -> bool:
    """True when a shared config file's test settings differ. A missing file has none."""
    name = Path(path).name
    if name not in SHARED_CONFIGS or (status == "A" and name not in _NEW_FILE_STEERS_TESTS):
        return False
    empty = "{}" if name == "package.json" else ""
    old = empty if status == "A" else before
    new = empty if status == "D" else after
    return bool(_test_config_view(path, old) != _test_config_view(path, new))


def added_debt_has_loosen_reason(added: list[str]) -> bool:
    """True when added debt-log lines include a Reason and a LOOSENED entry."""
    text = "\n".join(added)
    return _REASON_LINE.search(text) is not None and _LOOSENED_ENTRY.search(text) is not None


def _inserted_lines(before: str, after: str) -> list[str]:
    inserted: list[str] = []
    for line in difflib.ndiff(before.splitlines(), after.splitlines()):
        if line.startswith("+ "):
            inserted.append(line[2:])
    return inserted


def loosening_lacks_reason(root: Path, ref: str, baseline_rel: str, debt_rel: str) -> bool:
    """True when the worktree baseline is looser than ``ref`` and the debt log has no Reason."""
    top = toplevel(root)
    pre = prefix(root)
    mb = merge_base(root, ref)
    base_bl = show(top, mb, pre + baseline_rel)
    head_path = root / baseline_rel
    head_bl = head_path.read_text(encoding="utf-8") if head_path.is_file() else None
    loosened, _tightened = baseline_changes(base_bl, head_bl)
    if not loosened:
        return False
    base_debt = show(top, mb, pre + debt_rel) or ""
    debt_path = root / debt_rel
    head_debt = debt_path.read_text(encoding="utf-8") if debt_path.is_file() else ""
    return not added_debt_has_loosen_reason(_inserted_lines(base_debt, head_debt))


def _guard_table(text: str | None) -> Any:
    """The [guard] table of a config, or a marker that equals no table."""
    try:
        return tomllib.loads(text or "").get("guard", {})
    except tomllib.TOMLDecodeError:
        return "unreadable"


def _changes_review_policy(change: contracts.Change, config: Config) -> bool:
    """True when the change decides who may approve, or what runs the review."""
    if _matches(change.path, change.rel, config.guard.owner_only):
        return True
    return change.rel == CONFIG_NAME and _guard_table(change.base_text) != _guard_table(
        change.head_text
    )


def run_guard(
    config: Config,
    base: str,
    approved: bool = False,
    replay: bool = False,
    ci: bool = False,
    *,
    by_agent: bool = False,
) -> GuardReport:
    """Diff the working tree against ``base`` and report tampering.

    Git reports paths from the repository top level. When the Pawl root is a
    subdirectory, each path is also matched relative to the root, so
    ``pkg/pawl.toml`` is the gate config of a root at ``pkg/``.

    ``by_agent`` limits an approval to ``AGENT_APPROVABLE``; other blocks stay.
    """
    root = config.root
    top = toplevel(root)
    pre = prefix(root)
    mb = merge_base(root, base)
    registry = contracts.parse_registry(show(top, mb, pre + contracts.REGISTRY))
    report = GuardReport(base=f"{base} ({mb[:12]})", approved=approved, config_source=config.source)
    if pre:
        report.notes.append(f"root is {pre.rstrip('/')}/ inside the repository")
    inventory = changed_files(top, mb)
    changes = [
        contracts.Change(
            path,
            root_relative(path, pre),
            status,
            show(top, mb, path) if status != "A" else None,
            (top / path).read_text(encoding="utf-8", errors="replace")
            if (top / path).is_file()
            else None,
        )
        for status, path in inventory
    ]
    moves = contracts.detect_moves(changes, config.guard.contracts)
    debt_added: list[str] = []
    for old, new in sorted(moves.files.items()):
        report.findings.append(
            Finding(
                "SPEC_AUTHORITY_MOVED",
                "info",
                new,
                f"normative contract moved from {old}, content unchanged",
            )
        )
        rel_old = root_relative(old, pre) or old
        if registry is not None and rel_old in registry.get("files", {}):
            report.findings.append(
                Finding(
                    "SPEC_AUTHORITY_MOVED",
                    "warn",
                    old,
                    f"registered contract moved to {new}; run pawl contracts update",
                )
            )
    for (old_path, qualname), new_path in sorted(moves.docstrings.items()):
        report.findings.append(
            Finding(
                "SPEC_AUTHORITY_MOVED",
                "info",
                new_path,
                f"contract docstring {qualname} moved from {old_path}",
            )
        )
    test_changes: list[str] = []
    replay_inputs: list[str] = []
    full_replay = False
    for change in changes:
        path, rel, status = change.path, change.rel, change.status
        base_text, head_text = change.base_text, change.head_text
        # Shared collection inputs can affect tests without editing a test body.
        if Path(path).name in (*SHARED_CONFIGS, "conftest.py", "pytest.ini", "tox.ini"):
            replay_inputs.append(path)
            full_replay = True
        removed, added = (
            split_diff(diff_text(top, mb, path))
            if status != "A"
            else ([], (head_text or "").splitlines())
        )
        for p, detail in contracts.contract_findings(
            path,
            rel,
            status,
            base_text=base_text,
            head_text=head_text,
            patterns=config.guard.contracts,
            registry=registry,
            moves=moves,
        ):
            report.findings.append(Finding("SPEC_AUTHORITY_CHANGED", "block", p, detail))
        if rel == config.baseline:
            loosened, tightened = baseline_changes(base_text, head_text)
            loosened += _quarantine_over_limit(head_text, config.quarantine_max_days)
            for item in loosened:
                report.findings.append(Finding("BASELINE_LOOSENED", "block", path, item))
            for item in tightened:
                report.findings.append(Finding("BASELINE_TIGHTENED", "info", path, item))
            # The baseline is a gate file: every edit is on the record. Only a
            # change that is entirely a recognized tightening (the output of an
            # honest 'pawl update') is informational; anything else blocks.
            report.findings.append(
                Finding(
                    "PROTECTED_CHANGED",
                    "block" if loosened else "info",
                    path,
                    "baseline changed: "
                    + ("loosened or unrecognized change" if loosened else "tightening only"),
                )
            )
            continue
        if rel == config.debt_log:
            debt_added = list(added)
            # Every line counts: a heading carries the (LOOSENED) mark.
            if any(line.strip() for line in removed):
                report.findings.append(
                    Finding("DEBT_LOG_REWRITTEN", "block", path, "the debt log is append-only")
                )
            else:
                report.findings.append(
                    Finding("DEBT_LOG_CHANGED", "info", path, "debt log updated")
                )
            continue
        if rel == ESCALATIONS:
            opened = [line for line in added if re.match(r"^## .*\bopen\s*$", line)]
            closed = [line for line in removed if re.match(r"^## .*\bopen\s*$", line)]
            if closed:
                report.findings.append(
                    Finding(
                        "ESCALATION_RESOLVED",
                        "block",
                        path,
                        f"{len(closed)} escalation(s) closed in this change; a human must approve",
                    )
                )
            if opened:
                report.findings.append(
                    Finding(
                        "ESCALATION_OPEN",
                        "block",
                        path,
                        f"{len(opened)} open escalation(s): a human must decide",
                    )
                )
            continue
        if _matches(path, rel, config.guard.protected):
            verb = {"A": "added", "M": "modified", "D": "deleted"}.get(status, status)
            report.findings.append(
                Finding("PROTECTED_CHANGED", "block", path, f"protected gate file {verb}")
            )
        # Reported only where an agent can approve: elsewhere PROTECTED_CHANGED
        # already asks the owner.
        if config.guard.agent_reviewers and _changes_review_policy(change, config):
            report.findings.append(
                Finding("REVIEW_POLICY_CHANGED", "block", path, "changes who or what reviews")
            )
        for item in workflow_bypass_messages(path, status, base_text, head_text):
            report.findings.append(Finding("WORKFLOW_BYPASS", "block", path, item))
        is_test = _matches(path, rel, config.guard.tests)
        if is_test:
            if status != "A":
                test_changes.append(path)
            if status == "M" and base_text is not None and head_text is not None:
                disposition = classify(base_text, head_text, path)
                full_replay = full_replay or disposition.full_replay
                if disposition.review_required:
                    report.findings.append(
                        Finding("TEST_EXECUTION_CHANGED", "block", path, disposition.reason)
                    )
            if status == "D":
                report.findings.append(Finding("TEST_DELETED", "block", path, "test file deleted"))
                continue
            gone = _meaningful(removed)
            if gone:
                report.findings.append(
                    Finding(
                        "TEST_MODIFIED",
                        "block",
                        path,
                        f"{len(gone)} existing test line(s) changed or removed; "
                        "existing tests are read-only for agents",
                    )
                )
            for label in _scan(added, SKIP_MARKERS):
                report.findings.append(Finding("SKIP_ADDED", "block", path, f"added {label}"))
            if path.endswith(".py") and head_text:
                for name in shadowed_tests(head_text):
                    report.findings.append(
                        Finding(
                            "TEST_SHADOWED",
                            "block",
                            path,
                            f"{name} is defined twice; the first is never run",
                        )
                    )
        if path.endswith(".py"):
            for label in _scan(added, HOOK_PATTERNS):
                report.findings.append(Finding("HOOK_TAMPER", "block", path, f"added {label}"))
        if _test_config_changed(path, status, base_text, head_text):
            report.findings.append(
                Finding(
                    "TEST_CONFIG_CHANGED",
                    "block",
                    path,
                    "test runner or coverage settings changed",
                )
            )
        if (
            is_test
            and status != "D"
            and Path(path).name == "__init__.py"
            and set(_init_code(head_text)) - set(_init_code(base_text))
        ):
            report.findings.append(
                Finding(
                    "TEST_CONFIG_CHANGED",
                    "block",
                    path,
                    "a test package __init__ runs new code before the tests",
                )
            )
        if not is_test and status != "D":
            labels = _scan(added, SUSPICIOUS_BLOCK)
            # The added lines alone do not show a changed body under an old header.
            if (
                path.endswith(".py")
                and EQ_ALWAYS_TRUE not in labels
                and _always_equal(head_text) - _always_equal(base_text)
            ):
                labels.append(EQ_ALWAYS_TRUE)
            for label in labels:
                report.findings.append(Finding("SUSPICIOUS_CODE", "block", path, label))
            sev = "block" if config.guard.fail_on_suspicious else "warn"
            for label in _scan(added, SUSPICIOUS_WARN):
                report.findings.append(Finding("SUSPICIOUS_CODE", sev, path, label))
    required_replay = list(dict.fromkeys([*test_changes, *replay_inputs]))
    if replay and required_replay:
        report.findings += replay_base_tests(config, mb, required_replay, ci, full=full_replay)
    has_loosen = any(f.rule == "BASELINE_LOOSENED" for f in report.findings)
    if approved and has_loosen and not added_debt_has_loosen_reason(debt_added):
        report.approved = False
        approved = False
        report.findings.append(
            Finding(
                "APPROVAL_REJECTED",
                "block",
                config.debt_log,
                "approval has no recorded reason for this loosening",
            )
        )
        report.notes.append(
            "approval rejected: a loosening needs a Reason on a LOOSENED debt-log entry. "
            "Run 'pawl update --loosen --reason \"why\"'."
        )
    if approved:
        for f in report.findings:
            if f.severity != "block" or f.rule in NEVER_APPROVED:
                continue
            if not by_agent or f.rule in AGENT_APPROVABLE:
                f.severity = "approved"
    return report


WEAKENED_CODES = ("NEW_FAILURE", "MISSING_TESTS", "NEWLY_SKIPPED", "COLLECTION_DROP")


def replay_base_tests(
    config: Config, mb: str, paths: list[str], ci: bool, *, full: bool = False
) -> list[Finding]:
    """Run the base branch's versions of changed tests against the current code.

    If the original tests fail where the edited tests pass, the edit weakened
    the tests. This is how Baker et al. labeled cheating in agentic coding
    environments (https://arxiv.org/abs/2503.11926).

    When possible, replay is narrowed to the changed test files. If the
    narrowed replay cannot be trusted (it fails or reports a weakened-test
    code), the full suite is replayed instead.
    """
    from pawl.check import compare, measure_all

    top = toplevel(config.root)
    pre = prefix(config.root)
    base_baseline_text = show(top, mb, pre + config.baseline)
    if base_baseline_text is None:
        raise PawlError("REPLAY_UNAVAILABLE: no baseline on the base branch")
    tmp = Path(tempfile.mkdtemp(prefix="pawl-replay-"))
    wt = tmp / "wt"
    git(top, "worktree", "add", "--detach", str(wt), "HEAD")
    scope = "full suite"
    try:
        for status, path in changed_files(top, "HEAD"):
            dst = wt / path
            if status == "D":
                dst.unlink(missing_ok=True)
            elif (top / path).is_file():
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(top / path, dst)
        for path in paths:
            content = show(top, mb, path)
            if content is None:
                # Remove newly introduced fixtures/config from the original-test replay.
                (wt / path).unlink(missing_ok=True)
                continue
            (wt / path).parent.mkdir(parents=True, exist_ok=True)
            (wt / path).write_text(content, encoding="utf-8")
        cfg = replace(config, root=wt / pre if pre else wt, metrics=())
        base = parse_baseline(base_baseline_text)
        if pre:
            stripped = [p[len(pre) :] for p in paths if p.startswith(pre)]
            root_relative_paths: list[str] | None = (
                stripped if len(stripped) == len(paths) else None
            )
        else:
            root_relative_paths = list(paths)
        narrowed = (
            narrow_replay(cfg, base, root_relative_paths)
            if root_relative_paths is not None and not full
            else None
        )
        if narrowed is not None:
            ncfg, nbase = narrowed
            try:
                nm = measure_all(ncfg, ci=ci, orders=1)
                nresult = compare(ncfg, nbase, nm, lock=False)
            except PawlError:
                nresult = None
            if nresult is not None and not any(p.code in WEAKENED_CODES for p in nresult.problems):
                result = nresult
                scope = f"{len(paths)} changed test file(s)"
            else:
                result = compare(cfg, base, measure_all(cfg, ci=ci, orders=1), lock=False)
        else:
            result = compare(cfg, base, measure_all(cfg, ci=ci, orders=1), lock=False)
    finally:
        git(top, "worktree", "remove", "--force", str(wt), check=False)
        shutil.rmtree(tmp, ignore_errors=True)
    findings = []
    for p in result.problems:
        if p.code in WEAKENED_CODES:
            findings.append(
                Finding(
                    "TESTS_WEAKENED_REPLAY",
                    "block",
                    ", ".join(paths[:5]),
                    f"the original tests fail on this code ({p.code}: {p.message})",
                    p.ids,
                )
            )
    if not findings:
        findings.append(
            Finding(
                "REPLAY_PASSED",
                "info",
                ", ".join(paths[:5]),
                f"original tests still pass on this code (replayed {scope})",
            )
        )
    return findings
