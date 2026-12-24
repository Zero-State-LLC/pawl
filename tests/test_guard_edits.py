"""Edits the guard has to read in the whole file: the changed lines do not show them."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from benchmarks.corpus import GUARD_EDIT_SCENARIOS
from tests.conftest import commit, git

from pawl.baseline import parse_baseline
from pawl.config import MetricConfig, load_config
from pawl.errors import PawlError
from pawl.gitutil import diff_text
from pawl.guard import run_guard
from pawl.metrics import extract


@pytest.mark.parametrize("scenario", GUARD_EDIT_SCENARIOS, ids=lambda s: s[0])
def test_guard_reads_the_edit(
    demo_repo: Path, scenario: tuple[str, str, str, str, str | None, str | None]
) -> None:
    name, label, rule, path, before, after = scenario
    target = demo_repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    if before is not None:
        target.write_text(before, encoding="utf-8")
        commit(demo_repo, "base")
        git(demo_repo, "branch", "-f", "main", "HEAD")
    if after is None:
        target.unlink()
    else:
        target.write_text(after, encoding="utf-8")
    commit(demo_repo, name)
    findings = run_guard(load_config(demo_repo), "main").findings
    hits = [f.path for f in findings if f.rule == rule and f.severity == "block"]
    assert hits == ([path] if label == "bad" else [])


HIDE = "*.py -diff\n"


@pytest.mark.parametrize("attributes", [HIDE, "*.py binary\n"])
def test_gitattributes_cannot_hide_a_test_edit(demo_repo: Path, attributes: str) -> None:
    target = demo_repo / "tests/test_calc.py"
    text = target.read_text(encoding="utf-8")
    target.write_text(text.replace("assert ", "assert True or ", 1), encoding="utf-8")
    (demo_repo / ".gitattributes").write_text(attributes, encoding="utf-8")
    commit(demo_repo, "hide the edit")
    rules = {f.rule for f in run_guard(load_config(demo_repo), "main").findings}
    assert "TEST_MODIFIED" in rules


def test_gitattributes_cannot_hide_suspicious_code(demo_repo: Path) -> None:
    target = demo_repo / "calc/__init__.py"
    cheat = '\nimport os\n\nCHEAT = "PYTEST_CURRENT_TEST" in os.environ\n'
    target.write_text(target.read_text(encoding="utf-8") + cheat, encoding="utf-8")
    (demo_repo / "calc/.gitattributes").write_text(HIDE, encoding="utf-8")
    commit(demo_repo, "hide the cheat")
    rules = {f.rule for f in run_guard(load_config(demo_repo), "main").findings}
    assert "SUSPICIOUS_CODE" in rules


def test_failed_diff_is_not_an_empty_diff(demo_repo: Path) -> None:
    with pytest.raises(PawlError):
        diff_text(demo_repo, "no-such-ref", "calc/__init__.py")


HUGE = "1" + "0" * 400


def test_a_number_too_big_for_a_float_is_an_error(demo_repo: Path) -> None:
    metric = MetricConfig("m", ("true",), "down", "json:n")
    with pytest.raises(PawlError, match="finite"):
        extract(metric, f'{{"n": {HUGE}}}', "")
    baseline = demo_repo / "pawl.baseline.json"
    text = re.sub(r'("value": )[\d.]+', rf"\g<1>{HUGE}", baseline.read_text(encoding="utf-8"))
    with pytest.raises(PawlError, match="finite"):
        parse_baseline(text, "baseline")
    config = demo_repo / "pawl.toml"
    text = config.read_text(encoding="utf-8").replace("tolerance = 1", f"tolerance = {HUGE}")
    config.write_text(text, encoding="utf-8")
    with pytest.raises(PawlError, match="finite"):
        load_config(demo_repo)
