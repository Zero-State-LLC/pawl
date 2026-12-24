"""Edits the guard has to read in the whole file: the changed lines do not show them."""

from __future__ import annotations

from pathlib import Path

import pytest
from benchmarks.corpus import GUARD_EDIT_SCENARIOS
from tests.conftest import commit, git

from pawl.config import load_config
from pawl.guard import run_guard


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
