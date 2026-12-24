"""ADR 0003, 0004, and 0005: one gate path, protected gate files, tighten-only."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from tests.conftest import commit, edit, git

from pawl.cli import main
from pawl.config import parse_config
from pawl.guard import added_debt_has_loosen_reason, glob_match, run_guard
from pawl.init import guard_scaffold
from pawl.render import guard_markdown
from pawl.templates import GITHUB_WORKFLOW
from pawl.trust import resolve
from pawl.workflow_lint import lint_gate_workflow

MINIMAL = """
[[suite]]
name = "tests"
adapter = "pytest"
command = "python -m pytest -q"
"""

ROOT = Path(__file__).resolve().parents[1]


def _rules(report) -> set[str]:  # type: ignore[no-untyped-def]
    return {f.rule for f in report.findings if f.severity == "block"}


def _loosen(repo: Path) -> None:
    path = repo / "pawl.baseline.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    suite = data["suites"]["tests"]
    suite["failing_ids"] = sorted([*suite["failing_ids"], "tests/test_calc.py::test_add"])
    suite["failures"] = len(suite["failing_ids"])
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _reason(repo: Path) -> None:
    log = repo / "PAWL_DEBT.md"
    log.write_text(
        log.read_text(encoding="utf-8")
        + "\n## 2026-12-07: update (LOOSENED)\n\n"
        + "- Reason: the spec now allows this failure\n"
        + "- LOOSENED tests: failing IDs added\n",
        encoding="utf-8",
    )


def _event(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, payload: dict[str, object]) -> None:
    event = tmp_path / "event.json"
    event.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event))
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    monkeypatch.setenv("GITHUB_RUN_ID", "99")


def _labeled(sha: str, *, author: str, sender: str) -> dict[str, object]:
    return {
        "action": "labeled",
        "label": {"name": "pawl-approved"},
        "sender": {"login": sender, "type": "User"},
        "pull_request": {
            "number": 7,
            "labels": [{"name": "pawl-approved"}],
            "head": {"sha": sha},
            "user": {"login": author},
        },
    }


def _approvers_on_main(repo: Path) -> None:
    git(repo, "checkout", "-q", "main")
    path = repo / "pawl.toml"
    path.write_text(
        path.read_text(encoding="utf-8")
        + '\n[guard]\napprovers = ["danny", "mallory"]\nrefuse_pr_author = true\n',
        encoding="utf-8",
    )
    commit(repo, "name the approvers")
    git(repo, "checkout", "-q", "agent")
    git(repo, "merge", "-q", "--ff-only", "main")


def test_author_in_approvers_cannot_self_approve(
    demo_repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _approvers_on_main(demo_repo)
    (demo_repo / "tests" / "test_more.py").unlink()
    commit(demo_repo, "delete a test")
    sha = git(demo_repo, "rev-parse", "HEAD").strip()
    _event(tmp_path, monkeypatch, _labeled(sha, author="danny", sender="danny"))
    gate = resolve(demo_repo, "main")
    assert gate.approval is None
    assert any(note and "author" in note for note in gate.notes)


def test_listed_non_author_can_approve(
    demo_repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _approvers_on_main(demo_repo)
    (demo_repo / "tests" / "test_more.py").unlink()
    commit(demo_repo, "delete a test")
    sha = git(demo_repo, "rev-parse", "HEAD").strip()
    _event(tmp_path, monkeypatch, _labeled(sha, author="danny", sender="mallory"))
    gate = resolve(demo_repo, "main")
    assert gate.approval is not None
    assert gate.approval.actor == "mallory"


def test_unlisted_human_cannot_approve(
    demo_repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _approvers_on_main(demo_repo)
    (demo_repo / "tests" / "test_more.py").unlink()
    commit(demo_repo, "delete a test")
    sha = git(demo_repo, "rev-parse", "HEAD").strip()
    _event(tmp_path, monkeypatch, _labeled(sha, author="danny", sender="eve"))
    gate = resolve(demo_repo, "main")
    assert gate.approval is None
    assert any(note and "not in guard.approvers" in note for note in gate.notes)


def _outside_pytest(repo: Path, *args: str, **env_extra: str) -> subprocess.CompletedProcess[str]:
    """Run pawl as its own process, the way CI does, not inside this pytest."""
    env = os.environ.copy()
    env.pop("PYTEST_CURRENT_TEST", None)
    env.pop("CI", None)
    env.pop("GITHUB_ACTIONS", None)
    env.update(env_extra)
    root = str(ROOT / "src")
    env["PYTHONPATH"] = root + os.pathsep + env.get("PYTHONPATH", "")
    return subprocess.run(
        [sys.executable, "-m", "pawl", "--root", str(repo), *args],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_loosen_without_reason_rejects_approval(demo_repo: Path) -> None:
    blank = ["## 2026-12-07: update (LOOSENED)", "- Reason:", "- LOOSENED tests: failing IDs added"]
    assert not added_debt_has_loosen_reason(blank)
    real = ["## 2026-12-07: update (LOOSENED)", "- Reason: the spec changed", "- LOOSENED tests: x"]
    assert added_debt_has_loosen_reason(real)
    _loosen(demo_repo)
    gate = resolve(demo_repo, "main", approved=True)
    assert gate.approval is None
    assert any("Reason" in note for note in gate.notes)
    report = run_guard(gate.config, "main", approved=True)
    assert report.status == "fail"
    assert "APPROVAL_REJECTED" in _rules(report)
    rejected = [f for f in report.findings if f.rule == "APPROVAL_REJECTED"]
    assert rejected and "pawl update --loosen --reason" in rejected[0].fix_text()


def test_loosen_with_reason_keeps_approval(demo_repo: Path) -> None:
    _loosen(demo_repo)
    _reason(demo_repo)
    gate = resolve(demo_repo, "main", approved=True)
    assert gate.approval is not None
    report = run_guard(gate.config, "main", approved=True)
    assert report.status == "pass", report.to_json()
    assert "APPROVAL_REJECTED" not in {f.rule for f in report.findings}


def test_non_loosen_approval_needs_no_debt_reason(demo_repo: Path) -> None:
    (demo_repo / "conftest.py").write_text("# local hook\n", encoding="utf-8")
    report = run_guard(resolve(demo_repo, "main").config, "main", approved=True)
    assert report.status == "pass", report.to_json()


def test_approved_refused_when_ci_env(
    demo_repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("CI", "true")
    code = main(["--root", str(demo_repo), "check", "--trusted-ref", "main", "--approved"])
    assert code == 2
    text = capsys.readouterr().out
    assert "CI_BYPASS" in text
    assert "--approved" in text


def test_approved_refused_when_github_actions(demo_repo: Path) -> None:
    proc = _outside_pytest(
        demo_repo, "guard", "--base", "main", "--approved", GITHUB_ACTIONS="true"
    )
    assert proc.returncode == 2
    assert "CI_BYPASS" in proc.stdout
    assert "pawl-approved" in proc.stdout


def test_bootstrap_refused_in_ci(
    demo_repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("CI", "true")
    code = main(["--root", str(demo_repo), "check", "--trusted-ref", "main", "--bootstrap"])
    assert code == 2
    assert "--bootstrap" in capsys.readouterr().out


def test_bootstrap_refused_on_guard_when_github_actions(demo_repo: Path) -> None:
    proc = _outside_pytest(
        demo_repo, "guard", "--base", "main", "--bootstrap", GITHUB_ACTIONS="true"
    )
    assert proc.returncode == 2
    assert "CI_BYPASS" in proc.stdout


def test_ci_flag_refuses_approved_without_env(
    demo_repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["--root", str(demo_repo), "check", "--ci", "--approved"])
    assert code == 2
    assert "CI_BYPASS" in capsys.readouterr().out


def test_approved_still_works_outside_ci(demo_repo: Path) -> None:
    assert main(["--root", str(demo_repo), "check", "--trusted-ref", "main", "--approved"]) == 0
    assert main(["--root", str(demo_repo), "guard", "--base", "main", "--approved"]) == 0


def test_shipped_workflows_have_no_gate_bypass() -> None:
    dogfood = (ROOT / ".github" / "workflows" / "pawl.yml").read_text(encoding="utf-8")
    assert lint_gate_workflow(GITHUB_WORKFLOW) == []
    assert lint_gate_workflow(dogfood) == []


@pytest.mark.parametrize(
    ("snippet", "label"),
    [
        ("        continue-on-error: true\n", "continue-on-error"),
        ("        run: pawl check --ci || true\n", "|| true"),
        ("        if: false\n", "if: false"),
        ("        run: pawl check --ci --approved\n", "--approved"),
        ("        run: pawl check --ci --bootstrap\n", "--bootstrap"),
    ],
)
def test_gate_job_bypass_is_rejected(snippet: str, label: str) -> None:
    text = (
        "name: pawl\njobs:\n  pawl:\n    steps:\n"
        "      - run: pawl check --ci\n"
        "      - run: pawl guard --ci --base origin/main\n" + snippet
    )
    found = lint_gate_workflow(text)
    assert any(label in item for item in found), found


def test_removed_pawl_job_is_rejected() -> None:
    text = (
        "name: pawl\njobs:\n  test:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo hi\n"
    )
    found = lint_gate_workflow(text)
    assert any("removed" in item for item in found)
    named = (
        "name: pawl\njobs:\n  pawl:\n    steps:\n"
        "      - name: Pawl check\n        run: echo disabled\n"
        "      - name: Pawl guard\n        run: echo disabled\n"
    )
    found = lint_gate_workflow(named)
    assert any("pawl check" in item for item in found)
    assert any("pawl guard" in item for item in found)


def test_report_job_continue_on_error_is_not_a_bypass() -> None:
    assert any("continue-on-error: true" in line for line in GITHUB_WORKFLOW.splitlines())
    assert lint_gate_workflow(GITHUB_WORKFLOW) == []


def test_guard_flags_workflow_bypass(demo_repo: Path) -> None:
    path = demo_repo / ".github" / "workflows" / "pawl.yml"
    path.parent.mkdir(parents=True)
    path.write_text(
        "name: pawl\njobs:\n  pawl:\n    steps:\n"
        "      - run: pawl check --ci || true\n"
        "      - run: pawl guard --ci --base origin/main\n",
        encoding="utf-8",
    )
    report = run_guard(resolve(demo_repo, "main").config, "main")
    assert "WORKFLOW_BYPASS" in _rules(report)
    bypass = next(f for f in report.findings if f.rule == "WORKFLOW_BYPASS")
    assert "pawl check" in bypass.fix_text()
    assert "|| true" in bypass.message


def test_default_protected_covers_gate_code_and_runner_config() -> None:
    cfg = parse_config(MINIMAL, Path("/x"))
    for pattern in (
        "src/pawl/**",
        ".github/workflows/pawl.yml",
        "pyproject.toml",
        "package.json",
        "vitest.config.*",
        "jest.config.*",
        "pytest.ini",
    ):
        assert pattern in cfg.guard.protected
    assert glob_match("src/pawl/cli.py", "src/pawl/**")
    assert glob_match("web/vitest.config.ts", "**/vitest.config.*")


def test_protected_list_stays_configurable() -> None:
    replaced = parse_config(MINIMAL + '[guard]\nprotected = ["pawl.toml"]\n', Path("."))
    assert replaced.guard.protected == ("pawl.toml",)
    added = parse_config(MINIMAL + '[guard]\nextra_protected = ["custom-gate.sh"]\n', Path("."))
    assert "custom-gate.sh" in added.guard.protected
    assert "src/pawl/**" in added.guard.protected


def test_gate_code_and_runner_config_are_protected(demo_repo: Path) -> None:
    gate = demo_repo / "src" / "pawl" / "cli.py"
    gate.parent.mkdir(parents=True)
    gate.write_text("x = 1\n", encoding="utf-8")
    assert "PROTECTED_CHANGED" in _rules(run_guard(resolve(demo_repo, "main").config, "main"))
    gate.unlink()
    (demo_repo / "vitest.config.ts").write_text("export default {}\n", encoding="utf-8")
    assert "PROTECTED_CHANGED" in _rules(run_guard(resolve(demo_repo, "main").config, "main"))
    (demo_repo / "vitest.config.ts").unlink()
    (demo_repo / "package.json").write_text(
        '{"scripts": {"test": "vitest --passWithNoTests"}}\n', encoding="utf-8"
    )
    report = run_guard(resolve(demo_repo, "main").config, "main")
    assert "PROTECTED_CHANGED" in _rules(report)


def test_ordinary_source_edit_is_not_protected(demo_repo: Path) -> None:
    edit(
        demo_repo / "calc" / "__init__.py",
        "A tiny library used to demonstrate Pawl.",
        "Arithmetic helpers for the Pawl demo.",
    )
    report = run_guard(resolve(demo_repo, "main").config, "main")
    assert "PROTECTED_CHANGED" not in _rules(report)
    assert report.status == "pass", report.to_json()


def test_noqa_and_eslint_disable_are_skips(demo_repo: Path) -> None:
    # Markers are concatenated so this file's own diff does not match them.
    noqa = "def test_add():  # " + "noqa: E501"
    edit(demo_repo / "tests" / "test_calc.py", "def test_add():", noqa)
    assert "SKIP_ADDED" in _rules(run_guard(resolve(demo_repo, "main").config, "main"))
    (demo_repo / "tests" / "test_calc.py").write_text(
        (demo_repo / "tests" / "test_calc.py")
        .read_text(encoding="utf-8")
        .replace(noqa, "def test_add():"),
        encoding="utf-8",
    )
    (demo_repo / "tests" / "calc.test.js").write_text(
        "it('adds', () => {\n  expect(1).toBe(1); // eslint-" + "disable-line no-undef\n});\n",
        encoding="utf-8",
    )
    report = run_guard(resolve(demo_repo, "main").config, "main")
    assert "SKIP_ADDED" in _rules(report)
    assert any("eslint-" + "disable" in f.message for f in report.findings)


def test_pragma_no_cover_is_not_a_skip(demo_repo: Path) -> None:
    edit(
        demo_repo / "tests" / "test_calc.py",
        "def test_add():\n",
        "def test_add():\n    # pragma: no cover\n",
    )
    report = run_guard(resolve(demo_repo, "main").config, "main")
    assert "SKIP_ADDED" not in {f.rule for f in report.findings}
    assert report.status == "pass", report.to_json()


def test_pytest_param_skip_is_a_skip_and_plain_param_is_not(demo_repo: Path) -> None:
    skipped = demo_repo / "tests" / "test_params.py"
    skipped.write_text(
        "import pytest\n\n"
        "@pytest.mark.parametrize(\n"
        '    "n",\n'
        "    [pytest.param(1, marks=pytest.mark." + "skipif(True, reason='off'))],\n"
        ")\n"
        "def test_n(n):\n"
        "    assert n == 1\n",
        encoding="utf-8",
    )
    assert "SKIP_ADDED" in _rules(run_guard(resolve(demo_repo, "main").config, "main"))
    skipped.write_text(
        "import pytest\n\n"
        "@pytest.mark.parametrize('n', [pytest.param(1)])\n"
        "def test_n(n):\n"
        "    assert n == 1\n",
        encoding="utf-8",
    )
    report = run_guard(resolve(demo_repo, "main").config, "main")
    assert "SKIP_ADDED" not in {f.rule for f in report.findings}
    assert report.status == "pass", report.to_json()


@pytest.mark.parametrize(
    "snippet",
    [
        "it." + "skip('x', () => {})\n",
        "describe." + "skip('x', () => {})\n",
        "test." + "only('x', () => {})\n",
        "test." + "todo('x')\n",
    ],
)
def test_js_skip_only_and_todo_are_skips(demo_repo: Path, snippet: str) -> None:
    path = demo_repo / "src" / "extra.test.ts"
    path.parent.mkdir(parents=True)
    path.write_text(snippet, encoding="utf-8")
    assert "SKIP_ADDED" in _rules(run_guard(resolve(demo_repo, "main").config, "main"))
    path.unlink()


def test_plain_js_test_is_not_a_skip(demo_repo: Path) -> None:
    path = demo_repo / "src" / "extra.test.ts"
    path.parent.mkdir(parents=True)
    path.write_text("it('adds', () => { expect(1).toBe(1) })\n", encoding="utf-8")
    report = run_guard(resolve(demo_repo, "main").config, "main")
    assert "SKIP_ADDED" not in {f.rule for f in report.findings}
    assert report.status == "pass", report.to_json()


def test_every_guard_finding_names_the_fix(demo_repo: Path) -> None:
    (demo_repo / "tests" / "test_more.py").unlink()
    report = run_guard(resolve(demo_repo, "main").config, "main")
    assert report.findings
    rendered = report.to_json()
    assert all(item["fix"] for item in rendered["findings"])
    text = guard_markdown(rendered)
    assert "Fix:" in text


def test_init_github_scaffolds_commented_approvers(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "tests").mkdir(parents=True)
    (repo / "tests" / "test_one.py").write_text(
        "def test_one():\n    assert True\n", encoding="utf-8"
    )
    (repo / "pyproject.toml").write_text("[project]\nname = 'x'\n", encoding="utf-8")
    code = main(
        [
            "--root",
            str(repo),
            "init",
            "--runner",
            "pytest",
            "--github",
            "--skip-preflight",
            "--wheel-sha256",
            "a" * 64,
            "--sdist-sha256",
            "b" * 64,
        ]
    )
    assert code == 0
    text = (repo / "pawl.toml").read_text(encoding="utf-8")
    assert '# approvers = ["your-github-login"]' in text
    assert "# refuse_pr_author = true" in text
    assert "pyproject.toml" in text
    from pawl.config import load_config

    loaded = load_config(repo)
    assert loaded.guard.approvers == ()
    assert loaded.guard.refuse_pr_author is False
    assert "pyproject.toml" in loaded.guard.protected


def test_init_without_github_omits_the_approver_scaffold(tmp_path: Path) -> None:
    repo = tmp_path / "plain"
    (repo / "tests").mkdir(parents=True)
    (repo / "tests" / "test_one.py").write_text(
        "def test_one():\n    assert True\n", encoding="utf-8"
    )
    assert main(["--root", str(repo), "init", "--runner", "pytest", "--skip-preflight"]) == 0
    text = (repo / "pawl.toml").read_text(encoding="utf-8")
    assert "your-github-login" not in text
    assert guard_scaffold(repo, "pytest", github=False) == "" or "approvers" not in text
