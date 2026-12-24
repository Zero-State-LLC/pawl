"""Small git helpers. All reads; Pawl never commits or pushes."""

from __future__ import annotations

import subprocess
from pathlib import Path

from pawl.errors import PawlError


def git(root: Path, *args: str, check: bool = True) -> str:
    try:
        proc = subprocess.run(
            ["git", *args], cwd=root, capture_output=True, text=True, errors="replace", check=False
        )
    except FileNotFoundError as exc:
        raise PawlError("git is not installed") from exc
    if check and proc.returncode != 0:
        raise PawlError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout


def show(root: Path, ref: str, path: str) -> str | None:
    """Return file content at ``ref``, or None if it does not exist there."""
    proc = subprocess.run(
        ["git", "show", f"{ref}:{path}"],
        cwd=root,
        capture_output=True,
        text=True,
        errors="replace",
        check=False,
    )
    return proc.stdout if proc.returncode == 0 else None


def toplevel(root: Path) -> Path:
    """The repository's top-level directory. Paths in git refs and diffs are relative to it."""
    return Path(git(root, "rev-parse", "--show-toplevel").strip()).resolve()


def prefix(root: Path) -> str:
    """``root`` relative to the top level, with a trailing slash ("" at the top level)."""
    return git(root, "rev-parse", "--show-prefix").strip()


def merge_base(root: Path, base: str) -> str:
    out = git(root, "merge-base", base, "HEAD", check=False).strip()
    if not out:
        # Fall back to the ref itself (for example a shallow clone).
        out = git(root, "rev-parse", "--verify", base).strip()
    return out


def changed_files(root: Path, base: str) -> list[tuple[str, str]]:
    """Return ``[(status, path)]`` between ``base`` and the working tree, plus untracked files.

    Status is A, M, D. Renames are reported as a delete plus an add so a rename
    out of the collected pattern is visible.
    """
    # -z: without it git quotes unusual names ("tests/test_\\303\\251.py"), and a
    # quoted path matches no protected or test pattern.
    fields = git(root, "diff", "--name-status", "--no-renames", "-z", base, "--").split("\0")
    changes = [(s[0], path) for s, path in zip(fields[::2], fields[1::2], strict=False)]
    others = git(root, "ls-files", "--others", "--exclude-standard", "-z").split("\0")
    return changes + [("A", path) for path in others if path]


def diff_text(root: Path, base: str, path: str) -> str:
    # The branch owns .gitattributes, and `*.py -diff` would empty this diff.
    # --text and the --no flags make git print the lines whatever it says.
    flags = ("--text", "--no-ext-diff", "--no-textconv", "--no-renames", "-U0")
    return git(root, "--literal-pathspecs", "diff", *flags, base, "--", path)
