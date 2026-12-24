"""An independent agent may approve a gate change, for one commit and within limits."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from benchmarks.corpus import REVIEW_POLICY_SCENARIOS
from tests.conftest import ROOT, commit, git

from pawl.cli import main
from pawl.config import parse_config
from pawl.errors import ConfigError, PawlError
from pawl.review import LENSES, Packet, build_packet, prompt, verify
from pawl.trust import agent_label, label_approval
from pawl.workflow_lint import jobs

BOT = "pawl-reviewer[bot]"
TEST = "tests/test_more.py"


@pytest.fixture
def repo(demo_repo: Path) -> Path:
    """The demo repo with an agent reviewer on main, and one edited test on the branch."""
    config = demo_repo / "pawl.toml"
    text = config.read_text(encoding="utf-8")
    config.write_text(f'{text}\n[guard]\nagent_reviewers = ["{BOT}"]\n', encoding="utf-8")
    commit(demo_repo, "add an agent reviewer")
    git(demo_repo, "branch", "-f", "main", "HEAD")
    path = demo_repo / TEST
    path.write_text(path.read_text(encoding="utf-8").replace("7919", "7907"), encoding="utf-8")
    commit(demo_repo, "edit a test")
    return demo_repo


def _head(repo: Path) -> str:
    return git(repo, "rev-parse", "HEAD").strip()


def _label(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    name: str | None = None,
    sender: str = BOT,
    author: str = "danny",
    head: str | None = None,
) -> None:
    """Simulate the event of a label being applied to the pull request."""
    sha = head or _head(repo)
    name = name or agent_label("pawl-approved", sha)
    event = repo.parent / "event.json"
    payload = {
        "action": "labeled",
        "label": {"name": name},
        "sender": {"login": sender, "type": "Bot" if sender.endswith("[bot]") else "User"},
        "pull_request": {
            "number": 7,
            "labels": [{"name": name}],
            "head": {"sha": sha},
            "user": {"login": author},
        },
    }
    event.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event))


def _guard(repo: Path, capsys: pytest.CaptureFixture[str]) -> dict[str, Any]:
    main(["--root", str(repo), "guard", "--base", "main", "--json"])
    data: dict[str, Any] = json.loads(capsys.readouterr().out)
    return data


def _verdict(packet: Packet, **changes: Any) -> str:
    line = next(x for x in packet.diff.split("\n") if x.startswith("+") and "7907" in x)
    item = {
        "decision": "approve",
        "reason": "7907 is prime, so the assertion is as strong as before",
        "evidence": line,
    }
    data = {
        "head": packet.head,
        "decision": "approve",
        "summary": "ok",
        "findings": [{"id": key, **item} for key in packet.ids()],
    }
    return json.dumps({**data, **changes})


def test_agent_label_approves_the_reviewed_commit(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _guard(repo, capsys)["status"] == "fail"
    _label(repo, monkeypatch)
    data = _guard(repo, capsys)
    assert data["status"] == "pass"
    assert data["approval"]["source"] == "agent"
    assert data["approval_provenance"]["actor"] == BOT


@pytest.mark.parametrize(
    ("case", "kwargs"),
    [
        ("plain label", {"name": "pawl-approved"}),
        ("label for another commit", {"name": agent_label("pawl-approved", "a" * 40)}),
        ("reviewer opened the pull request", {"author": BOT}),
        ("unlisted bot", {"sender": "other[bot]"}),
        ("person using the agent label", {"sender": "danny", "author": "eve"}),
    ],
)
def test_other_labels_do_not_approve(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    case: str,
    kwargs: dict[str, str],
) -> None:
    _label(repo, monkeypatch, **kwargs)
    assert _guard(repo, capsys)["status"] == "fail", case


def test_push_after_review_is_not_approved(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    reviewed = _head(repo)
    (repo / "calc/extra.py").write_text("X = 1\n", encoding="utf-8")
    commit(repo, "push after the review")
    _label(repo, monkeypatch, name=agent_label("pawl-approved", reviewed))
    approval, note = label_approval("pawl-approved", repo, agent_reviewers=(BOT,))
    assert approval is None
    assert note is None


def test_branch_cannot_list_its_own_reviewer(
    demo_repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config = demo_repo / "pawl.toml"
    text = config.read_text(encoding="utf-8")
    config.write_text(f'{text}\n[guard]\nagent_reviewers = ["{BOT}"]\n', encoding="utf-8")
    commit(demo_repo, "appoint myself")
    _label(demo_repo, monkeypatch)
    assert _guard(demo_repo, capsys)["status"] == "fail"


@pytest.mark.parametrize("scenario", REVIEW_POLICY_SCENARIOS, ids=lambda s: s[0])
def test_agent_cannot_change_the_review_policy(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    scenario: tuple[str, str, str, str, str],
) -> None:
    name, label, path, old, new = scenario
    target = repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    text = target.read_text(encoding="utf-8").replace(old, new) if old else new
    target.write_text(text, encoding="utf-8")
    commit(repo, name)
    _label(repo, monkeypatch)
    blocks = [f["rule"] for f in _guard(repo, capsys)["findings"] if f["severity"] == "block"]
    assert blocks == (["REVIEW_POLICY_CHANGED"] if label == "bad" else [])
    owner = verify(build_packet(repo, "main"), {}).status == "owner"
    assert owner == (label == "bad")


def test_agent_cannot_clear_an_escalation(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["--root", str(repo), "escalate", "the spec and the test conflict"])
    git(repo, "add", "-f", ".pawl/ESCALATIONS.md")
    commit(repo, "escalate")
    capsys.readouterr()
    _label(repo, monkeypatch)
    blocks = [f["rule"] for f in _guard(repo, capsys)["findings"] if f["severity"] == "block"]
    assert blocks == ["ESCALATION_OPEN"]


def test_two_sound_verdicts_approve(repo: Path) -> None:
    packet = build_packet(repo, "main")
    good = _verdict(packet)
    outcome = verify(packet, {"a": good, "b": good})
    assert (outcome.status, outcome.exit_code) == ("approved", 0)
    assert outcome.label == agent_label("pawl-approved", _head(repo))


@pytest.mark.parametrize(
    ("changes", "why"),
    [
        ({"decision": "reject", "summary": "weaker"}, "rejected: weaker"),
        ({"head": "b" * 40}, "reviews"),
        ({"findings": []}, "was not reviewed"),
        ({"findings": "all fine"}, "not a verdict"),
        ({"findings": [{"id": "F9", "decision": "approve"}]}, "unknown"),
        ({"findings": [{"id": "F1", "decision": "approve", "reason": "ok"}]}, "without a reason"),
        (
            {
                "findings": [
                    {"id": "F1", "decision": "approve", "reason": "x" * 30, "evidence": "y"}
                ]
            },
            "not a changed line",
        ),
        pytest.param(
            {"findings": [{"id": "F1", "decision": "reject", "reason": "weaker assertion"}]},
            "rejected: weaker assertion",
            # Keeps the ID the baseline records.
            id="changes7-F1 TEST_MODIFIED rejected: weaker assertion",
        ),
    ],
)
def test_one_unsound_verdict_rejects(repo: Path, changes: dict[str, Any], why: str) -> None:
    packet = build_packet(repo, "main")
    outcome = verify(packet, {"a": _verdict(packet), "b": _verdict(packet, **changes)})
    assert (outcome.status, outcome.exit_code, outcome.label) == ("rejected", 1, "")
    assert why in "\n".join(outcome.problems)


def test_one_verdict_or_broken_json_is_not_enough(repo: Path) -> None:
    packet = build_packet(repo, "main")
    good = _verdict(packet)
    assert verify(packet, {"a": good}).status == "rejected"
    assert verify(packet, {"a": good, "b": "Sure! " + good}).status == "rejected"


def test_prompt_keeps_the_diff_inside_the_boundary(repo: Path) -> None:
    packet = build_packet(repo, "main")
    for lens in LENSES:
        text = prompt(packet, lens)
        _, inside, after = text.split(f"BOUNDARY {packet.head}")
        assert packet.diff in inside
        assert not after.strip()


def test_packet_refuses_what_an_agent_cannot_read(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (repo / "loose.txt").write_text("x", encoding="utf-8")
    with pytest.raises(PawlError, match="clean checkout"):
        build_packet(repo, "main")
    # A branch can hide a file's diff with an attribute; the packet must not.
    (repo / "loose.txt").unlink()
    (repo / ".gitattributes").write_text("*.py -diff\n", encoding="utf-8")
    commit(repo, "hide the diff")
    with pytest.raises(PawlError, match="undiffable"):
        build_packet(repo, "main")
    (repo / ".gitattributes").write_text("", encoding="utf-8")
    commit(repo, "show it")
    monkeypatch.setattr("pawl.review.MAX_DIFF", 10)
    with pytest.raises(PawlError, match="split the change"):
        build_packet(repo, "main")


def test_review_needs_a_configured_reviewer(demo_repo: Path) -> None:
    with pytest.raises(PawlError, match="agent_reviewers is empty"):
        build_packet(demo_repo, "main")


def test_cli_round_trip(repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = ["--root", str(repo), "review"]
    assert main([*root, "schema"]) == 0
    assert "findings" in json.loads(capsys.readouterr().out)["properties"]
    assert main([*root, "prompt", "--base", "main", "--lens", "necessity"]) == 0
    assert "NECESSITY" in capsys.readouterr().out
    verdict = tmp_path / "v.json"
    verdict.write_text(_verdict(build_packet(repo, "main")), encoding="utf-8")
    once = [*root, "verify", "--base", "main", "--verdict", str(verdict)]
    assert main(once) == 1  # one file is one verdict, however often it is passed
    assert main([*once, "--verdict", str(verdict)]) == 1
    capsys.readouterr()
    assert main([*root, "verify", "--base", "main", "--verdict", "absent.json"]) == 2


def test_config_rejects_unclear_reviewer_settings(tmp_path: Path) -> None:
    suite = '[[suite]]\nname = "t"\nadapter = "pytest"\ncommand = "pytest"\n[guard]\n'
    with pytest.raises(ConfigError, match="both"):
        parse_config(suite + 'approvers = ["a"]\nagent_reviewers = ["a"]\n', tmp_path)
    with pytest.raises(ConfigError, match="agent_reviewers"):
        parse_config(suite + 'agent_reviewers = "a"\n', tmp_path)
    wider = parse_config(suite + 'owner_only = ["infra/**"]\n', tmp_path).guard.owner_only
    assert {"infra/**", "CODEOWNERS"} <= set(wider)


def test_example_workflow_separates_reading_from_approving() -> None:
    """The job that reads untrusted text has no App key; the App key runs verify first."""
    text = (ROOT / "integrations/github/pawl-review.yml").read_text(encoding="utf-8")
    found = jobs(text)
    assert set(found) == {"plan", "review", "approve"}
    assert "secrets." not in found["plan"]
    assert "APP_PRIVATE_KEY" not in found["review"]
    assert "ANTHROPIC_API_KEY" not in found["approve"]
    assert '--tools ""' in found["review"]
    assert found["approve"].index("review verify") < found["approve"].index("create-github-app")
    assert found["review"].count("persist-credentials: false") == 1
    assert found["approve"].count("persist-credentials: false") == 1
