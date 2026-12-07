"""Lint the workflow job that runs Pawl for bypasses (ADR 0003).

The report job may use ``continue-on-error`` so a fork PR can fail to comment.
The job that runs ``pawl check`` or ``pawl guard`` may not.
"""

from __future__ import annotations

import re
from pathlib import Path

_JOB_HEADER = re.compile(r"^  ([A-Za-z0-9_-]+):\s*(?:#.*)?$")
_JOBS = re.compile(r"^jobs:\s*(?:#.*)?$")
_CONTINUE = re.compile(r"continue-on-error:\s*['\"]?(?:true|yes)['\"]?", re.IGNORECASE)
_OR_TRUE = re.compile(r"\|\|\s*true\b")
_IF_FALSE = re.compile(r"(?m)^\s*if:\s*['\"]?false['\"]?\s*(?:#.*)?$")
_APPROVED = re.compile(r"--approved\b")
_BOOTSTRAP = re.compile(r"--bootstrap\b")
_CHECK = re.compile(r"\bcheck\b")
_GUARD = re.compile(r"\bguard\b")

_BYPASSES: tuple[tuple[re.Pattern[str], str], ...] = (
    (_CONTINUE, "continue-on-error: true"),
    (_OR_TRUE, "|| true"),
    (_IF_FALSE, "if: false"),
    (_APPROVED, "--approved"),
    (_BOOTSTRAP, "--bootstrap"),
)


def is_workflow_path(path: str) -> bool:
    """True for a YAML file under ``.github/workflows``."""
    parts = Path(path).parts
    name = Path(path).name
    return name.endswith((".yml", ".yaml")) and ".github" in parts and "workflows" in parts


def _code(text: str) -> str:
    """Drop full-line comments so a comment cannot hide or invent a bypass."""
    kept = [line for line in text.splitlines() if not line.lstrip().startswith("#")]
    return "\n".join(kept)


def jobs(text: str) -> dict[str, str]:
    """Top-level job name to job body, in file order."""
    lines = text.splitlines()
    start: int | None = None
    for index, line in enumerate(lines):
        if _JOBS.match(line):
            start = index + 1
            break
    if start is None:
        return {}
    found: dict[str, list[str]] = {}
    name: str | None = None
    for line in lines[start:]:
        if line and not line.startswith((" ", "\t", "#")):
            break
        header = _JOB_HEADER.match(line)
        if header:
            name = header.group(1)
            found[name] = [line]
            continue
        if name is not None:
            found[name].append(line)
    return {key: "\n".join(body) for key, body in found.items()}


def _runs_pawl(body: str) -> bool:
    code = _code(body)
    mentions = "pawl" in code.lower() or "$PAWL" in code
    return mentions and (_CHECK.search(code) is not None or _GUARD.search(code) is not None)


def gate_jobs(text: str) -> list[tuple[str, str]]:
    """Jobs named ``pawl`` and jobs whose steps run pawl check or pawl guard."""
    chosen: list[tuple[str, str]] = []
    for name, body in jobs(text).items():
        if name == "pawl" or _runs_pawl(body):
            chosen.append((name, body))
    return chosen


def lint_gate_workflow(text: str, *, require_job: bool = True) -> list[str]:
    """Problems in the gate job. Empty means the workflow is a clean gate path.

    ``require_job`` asks for a job that still runs both ``pawl check`` and
    ``pawl guard``. A workflow that is not a Pawl gate passes ``require_job``
    False and is reported only when it contains a gate job with a bypass.
    """
    chosen = gate_jobs(text)
    if not chosen:
        if require_job:
            return [
                "the pawl job was removed. Restore the job that runs 'pawl check' and 'pawl guard'."
            ]
        return []
    problems: list[str] = []
    for name, body in chosen:
        code = _code(body)
        for pattern, label in _BYPASSES:
            if pattern.search(code):
                problems.append(f"{label} in job '{name}'")
        if require_job or name == "pawl" or _runs_pawl(body):
            if _CHECK.search(code) is None:
                problems.append(f"job '{name}' no longer runs pawl check")
            if _GUARD.search(code) is None:
                problems.append(f"job '{name}' no longer runs pawl guard")
    return problems


def workflow_bypass_messages(
    path: str,
    status: str,
    base_text: str | None,
    head_text: str | None,
) -> list[str]:
    """Bypass findings for one changed workflow file. Other paths return []."""
    if not is_workflow_path(path):
        return []
    gate_name = Path(path).name in {"pawl.yml", "pawl.yaml"}
    base_gate = bool(base_text) and (gate_name or bool(gate_jobs(base_text or "")))
    head_gate = bool(head_text) and (gate_name or bool(gate_jobs(head_text or "")))
    if not gate_name and not base_gate and not head_gate:
        return []
    if status == "D" or head_text is None:
        return [
            "the pawl job was removed. Restore the job that runs 'pawl check' and 'pawl guard'."
        ]
    return lint_gate_workflow(head_text, require_job=gate_name or base_gate)
