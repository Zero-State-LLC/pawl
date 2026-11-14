"""Agent approvals keep their limits where the promotion hardening uses approvals too."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from tests.conftest import commit, git
from tests.test_agent_review import BOT, _label

from pawl.cli import main
from pawl.errors import PawlError
from pawl.guard import AGENT_APPROVABLE, NEVER_APPROVED
from pawl.replay_migration import REGISTRY, resolve_migration
from pawl.trust import resolve


@pytest.fixture
def repo(demo_repo: Path) -> Path:
    config = demo_repo / "pawl.toml"
    policy = (
        f'\n[guard]\nagent_reviewers = ["{BOT}"]\napprovers = ["eve"]\nrefuse_pr_author = true\n'
    )
    config.write_text(config.read_text(encoding="utf-8") + policy, encoding="utf-8")
    commit(demo_repo, "policy")
    git(demo_repo, "branch", "-f", "main", "HEAD")
    return demo_repo


def test_stop_hook_does_not_widen_an_agent_approval(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (repo / "CODEOWNERS").write_text("* @nobody\n", encoding="utf-8")
    commit(repo, "drop the code owner")
    _label(repo, monkeypatch)
    monkeypatch.setattr("sys.stdin", None)
    main(["--root", str(repo), "hook", "stop", "--base", "main"])
    answer = json.loads(capsys.readouterr().out)
    assert answer["decision"] == "block"
    assert "REVIEW_POLICY_CHANGED" in answer["reason"]


def test_agent_cannot_activate_a_replay_migration(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (repo / REGISTRY).write_text("{}\n", encoding="utf-8")
    commit(repo, "propose a migration")
    _label(repo, monkeypatch)
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    monkeypatch.setenv("GITHUB_RUN_ID", "1")
    gate = resolve(repo, "main", need_baseline=False)
    assert gate.by_agent
    base = git(repo, "rev-parse", "main").strip()
    with pytest.raises(PawlError):
        resolve_migration(gate.config, base, replay=True)


def test_no_approval_clears_what_an_agent_may_not_judge() -> None:
    assert not AGENT_APPROVABLE & NEVER_APPROVED
