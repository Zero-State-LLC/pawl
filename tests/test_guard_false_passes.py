"""Changes that 0.6.0 let through: each one weakened the gate with a green guard."""

from __future__ import annotations

from pathlib import Path

import pytest
from tests.conftest import commit, git

from pawl.baseline import parse_baseline
from pawl.config import MetricConfig, load_config
from pawl.errors import ConfigError, ParseError
from pawl.gitutil import changed_files
from pawl.guard import Finding, run_guard, split_diff
from pawl.metrics import extract


def _on_base(repo: Path, path: str, text: str) -> None:
    """Put a file on main, then continue on the agent branch from there."""
    target = repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    commit(repo, f"add {path}")
    git(repo, "branch", "-f", "main", "HEAD")


def _blocks(repo: Path) -> set[str]:
    findings: list[Finding] = run_guard(load_config(repo), "main").findings
    return {f.rule for f in findings if f.severity == "block"}


def test_removed_line_that_starts_with_dashes_is_a_test_edit(demo_repo: Path) -> None:
    _on_base(demo_repo, "tests/test_sql.py", 'SQL = """\n-- expect 5 rows\n"""\n')
    (demo_repo / "tests/test_sql.py").write_text('SQL = """\n"""\n', encoding="utf-8")
    assert "TEST_MODIFIED" in _blocks(demo_repo)


def test_split_diff_reads_file_lines_only_in_the_header() -> None:
    diff = "diff --git a/x b/x\n--- a/x\n+++ b/x\n@@ -1 +1 @@\n--- old\n+++ new\n"
    assert split_diff(diff + diff) == (["-- old"] * 2, ["++ new"] * 2)


def test_rust_attribute_is_not_a_comment(demo_repo: Path) -> None:
    before = '#[test]\n#[should_panic(expected = "overflow")]\nfn t() { f(); }\n'
    _on_base(demo_repo, "tests/t.rs", before)
    after = before.replace('(expected = "overflow")', "")
    (demo_repo / "tests/t.rs").write_text(after, encoding="utf-8")
    assert "TEST_MODIFIED" in _blocks(demo_repo)


@pytest.mark.parametrize("comment", ["# note", "// note"])
def test_comment_only_edit_is_still_allowed(demo_repo: Path, comment: str) -> None:
    _on_base(demo_repo, "tests/t.rs", f"{comment}\nfn t() {{}}\n")
    (demo_repo / "tests/t.rs").write_text("fn t() {}\n", encoding="utf-8")
    assert "TEST_MODIFIED" not in _blocks(demo_repo)


def test_debt_log_heading_cannot_lose_its_loosened_mark(demo_repo: Path) -> None:
    log = (demo_repo / "PAWL_DEBT.md").read_text(encoding="utf-8")
    log += "\n## 2026-12-01: update (LOOSENED)\n\n- Reason: x\n- LOOSENED tests: y\n"
    _on_base(demo_repo, "PAWL_DEBT.md", log)
    relabeled = log.replace("(LOOSENED)", "(tightened)")
    (demo_repo / "PAWL_DEBT.md").write_text(relabeled, encoding="utf-8")
    assert "DEBT_LOG_REWRITTEN" in _blocks(demo_repo)


@pytest.mark.parametrize("name", ["test_\u00e9.py", 'test_"q".py', "test_tab\t.py"])
def test_unusual_file_names_are_still_test_files(demo_repo: Path, name: str) -> None:
    _on_base(demo_repo, f"tests/{name}", "def test_a():\n    assert 1 == 1\n")
    edited = "def test_a():\n    assert True\n"
    (demo_repo / "tests" / name).write_text(edited, encoding="utf-8")
    (demo_repo / "tests" / f"new_{name}").write_text(edited, encoding="utf-8")
    listed = changed_files(demo_repo, "main")
    assert listed == [("M", f"tests/{name}"), ("A", f"tests/new_{name}")]
    assert "TEST_MODIFIED" in _blocks(demo_repo)


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity", "true"])
def test_baseline_metric_must_be_a_finite_number(demo_repo: Path, value: str) -> None:
    path = demo_repo / "pawl.baseline.json"
    text = path.read_text(encoding="utf-8").replace('"value": 1.0', f'"value": {value}')
    with pytest.raises(ConfigError, match="finite"):
        parse_baseline(text)
    path.write_text(text, encoding="utf-8")
    assert "BASELINE_LOOSENED" in _blocks(demo_repo)


@pytest.mark.parametrize(
    ("spec", "stdout"),
    [
        ("regex:cov (\\S+)", "cov nan"),
        ("regex:cov (\\S+)", "cov inf"),
        ("json:cov", '{"cov": NaN}'),
    ],
)
def test_measured_metric_must_be_finite(spec: str, stdout: str) -> None:
    metric = MetricConfig(name="cov", command=("x",), direction="up", extract=spec)
    with pytest.raises(ParseError, match="not finite"):
        extract(metric, stdout, "")
