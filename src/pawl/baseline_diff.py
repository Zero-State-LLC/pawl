"""Classify a baseline change as tightening or loosening, and find its recorded reason.

Shared by the guard, which reports the change, and by trust, which refuses an
approval for a loosening that records no reason.
"""

from __future__ import annotations

import difflib
import re
from pathlib import Path

from pawl.baseline import Quarantine, parse_baseline
from pawl.errors import PawlError
from pawl.gitutil import merge_base, prefix, show, toplevel

_REASON_LINE = re.compile(r"(?m)^- Reason:[ \t]+\S")
_LOOSENED_ENTRY = re.compile(r"(?m)^(?:## .*\(LOOSENED\)|- LOOSENED\b)")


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
