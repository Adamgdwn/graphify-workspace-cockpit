"""The Working copies view and its nudges (Chunk 11, slice 11d).

Reads what the copy scan stored in the copy inventory (``copy_status`` from
slice 11b, ``copy_authors`` from 11c) and combines it with the owner's review.
The review is kept by finding fingerprint, beside the overlap review statuses:

- ``current_copy``: the copy the owner marked current. It replaces the scan's
  choice when the next steps are worded.
- ``dismissed_copies``: copies the owner keeps on purpose. They get no more
  nudges.
- ``status``: the review status overlaps use. ``dismissed`` hides the whole
  group; ``task-created`` means a recommendation exists for it.

A group's fingerprint comes from its copies, so a copy added or removed starts
a new review.

Next steps are suggestions in words. The cockpit never moves, merges or
deletes a copy; that stays with the owner.
"""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from urllib.request import pathname2url

from . import working_copies as wc
from .working_copy_authors import who_text
from .working_copy_status import work_text

_STATUS_ORDER = {"diverged": 0, "stale copies": 1, "in step": 2}
_SCAN_COMMAND = "python -m backend.lookup copies scan"
HANDS_OFF = "The cockpit only reports: moving, merging and deleting copies stay with you."


def _open(index_file: Path) -> sqlite3.Connection | None:
    """The copy inventory, read-only, or None before the first copy scan. Opening it creates nothing."""
    path = wc.inventory_path(index_file)
    if not path.is_file():
        return None
    return sqlite3.connect(f"file:{pathname2url(str(path))}?mode=ro", uri=True)


def copy_report(index_file: Path, reviews: dict[str, dict]) -> dict:
    """Every copy group with its verdict, copies, attribution, the owner's review and the next steps."""
    conn = _open(index_file)
    if conn is None:
        return {"status": "not_scanned", "reason": f"no copy scan yet; run: {_SCAN_COMMAND}", "groups": []}
    try:
        meta = dict(conn.execute("SELECT key, value FROM scan_meta").fetchall())
        rows = conn.execute("SELECT fingerprint, summary, detail FROM copy_status").fetchall()
        authors: dict[str, dict[str, dict]] = defaultdict(dict)
        for fingerprint, handle, detail in conn.execute("SELECT fingerprint, handle, detail FROM copy_authors"):
            authors[fingerprint][handle] = json.loads(detail)
    except sqlite3.OperationalError:
        return {"status": "not_scanned", "groups": [],
                "reason": f"the copy inventory is from an older scan; run: {_SCAN_COMMAND}"}
    finally:
        conn.close()
    groups = [group_view(fingerprint, summary, json.loads(detail), authors.get(fingerprint, {}),
                         reviews.get(fingerprint, {})) for fingerprint, summary, detail in rows]
    groups.sort(key=lambda g: (not g["needs_attention"], _STATUS_ORDER.get(g["status"], 9), g["keeper"] or ""))
    return {"status": "ok", "reason": None, "scanned_at": meta.get("scanned_at"), "groups": groups,
            "attention": sum(1 for g in groups if g["needs_attention"])}


def find_group(index_file: Path, fingerprint: str, reviews: dict[str, dict]) -> dict | None:
    return next((g for g in copy_report(index_file, reviews)["groups"] if g["fingerprint"] == fingerprint), None)


def group_view(fingerprint: str, summary: str, detail: dict, authors: dict[str, dict], review: dict) -> dict:
    handles = [copy["handle"] for copy in detail["copies"]]
    owner = review.get("current_copy") if review.get("current_copy") in handles else None
    dismissed = [h for h in review.get("dismissed_copies") or [] if h in handles]
    chosen = owner or detail["current"]
    keeper = chosen or suggested_keeper(detail)
    status = review.get("status") or "untriaged"
    steps = [] if status == "dismissed" else next_steps(detail, keeper, suggested=chosen is None,
                                                        dismissed=set(dismissed))
    return {
        "fingerprint": fingerprint, "status": detail["status"], "summary": summary,
        "computed_current": detail["current"], "owner_current": owner, "keeper": keeper,
        "review_status": status, "recommendation_id": review.get("recommendation_id"),
        "dismissed_copies": dismissed,
        "copies": [copy_view(copy, detail, keeper, chosen is None, authors.get(copy["handle"]), dismissed)
                   for copy in detail["copies"]],
        "next_steps": steps,
        "needs_attention": bool(steps) and status not in ("dismissed", "task-created"),
    }


def suggested_keeper(detail: dict) -> str | None:
    """With no current copy: a full root before a metadata one, a git copy before a plain folder, then the newest."""
    candidates = [c for c in detail["copies"] if c["in_verdict"]]
    best = min(candidates, key=lambda c: (c["mode"] == "metadata", c["kind"] != "git", -c["newest_change_ns"],
                                          c["handle"]), default=None)
    return best["handle"] if best else None


def _side(detail: dict, this: str, other: str) -> tuple[dict, int] | None:
    """What ``this`` copy has that ``other`` lacks, and the pair's unconfirmed count; None when not compared."""
    for pair in detail["pairs"]:
        if (pair["a"], pair["b"]) == (this, other):
            return pair["a_has"], pair["unconfirmed"]
        if (pair["b"], pair["a"]) == (this, other):
            return pair["b_has"], pair["unconfirmed"]
    return None


def _role(copy: dict, detail: dict, keeper: str | None, open_choice: bool, dismissed: list[str]) -> str:
    handle = copy["handle"]
    if not copy["in_verdict"]:
        return "worktree"
    if handle in dismissed:
        return "dismissed"
    if handle == keeper:
        return "suggested" if open_choice else "current"
    has, lacks = _side(detail, handle, keeper), _side(detail, keeper, handle)
    if has and work_text(has[0]):
        return "holds work"
    return "behind" if lacks and work_text(lacks[0]) else "in step"


def copy_view(copy: dict, detail: dict, keeper: str | None, open_choice: bool, authors: dict | None,
              dismissed: list[str]) -> dict:
    handle = copy["handle"]
    has = _side(detail, handle, keeper) if keeper and handle != keeper else None
    lacks = _side(detail, keeper, handle) if keeper and handle != keeper else None
    return {
        "handle": handle, "mode": copy["mode"], "kind": copy["kind"], "worktree": copy["worktree"],
        "in_verdict": copy["in_verdict"], "branch": copy["branch"], "unpushed": copy["unpushed"],
        "uncommitted": len(copy["uncommitted"]), "newest_change": _iso(copy["newest_change_ns"]),
        "role": _role(copy, detail, keeper, open_choice, dismissed),
        "has": work_text(has[0]) if has else "", "lacks": work_text(lacks[0]) if lacks else "",
        "unconfirmed": has[1] if has else 0,
        "who": who_text(authors) if authors else "",
    }


def next_steps(detail: dict, keeper: str | None, suggested: bool, dismissed: set[str]) -> list[str]:
    """What to do with each copy, relative to the copy to keep. Dismissed copies and worktrees are left alone."""
    if keeper is None:
        return []
    steps = []
    if suggested and detail["status"] == "diverged":
        steps.append(f"Choose the copy to keep and mark it current. Suggested: {keeper}.")
    steps += [_copy_step(detail, copy["handle"], keeper) for copy in detail["copies"]
              if copy["handle"] != keeper and copy["in_verdict"] and copy["handle"] not in dismissed]
    kept = next((c for c in detail["copies"] if c["handle"] == keeper), None)
    if kept and kept["unpushed"]:
        steps.append(f"Push the {kept['unpushed']} commit{'s' if kept['unpushed'] != 1 else ''} {keeper} has not "
                     f"pushed, so the kept copy is safe off this machine.")
    return steps


def _copy_step(detail: dict, handle: str, keeper: str) -> str:
    """Fold a copy's own work into the kept copy, or archive it when it has none."""
    found = _side(detail, handle, keeper)
    has, unconfirmed = (work_text(found[0]), found[1]) if found else ("", 0)
    if has:
        return f"Fold into {keeper} what only {handle} has: {has}. Then archive {handle}."
    lacks = _side(detail, keeper, handle)
    check = (f" First compare the {unconfirmed} files with the same size and another time: the scan did not "
             f"open them.") if unconfirmed else ""
    reason = f"it holds nothing {keeper} lacks" if lacks and work_text(lacks[0]) else f"it matches {keeper}"
    return f"Archive {handle}: {reason}.{check}"


def copy_task(group: dict) -> dict:
    """The parts of a recommendation for one copy group: title, summary, evidence and action plan."""
    keeper = group["keeper"] or ""
    name = PurePosixPath(keeper.split(":", 1)[-1]).name or keeper
    verb = {"diverged": "Fold diverged copies", "stale copies": "Archive stale copies"}.get(group["status"],
                                                                                          "Tidy copies")
    steps = group["next_steps"] or ["Review the copies and archive any you no longer need."]
    lines = [f"- {c['handle']}: {c['role']}" + (f"; who: {c['who']}" if c["who"] else "") for c in group["copies"]]
    others = [c["handle"] for c in group["copies"] if c["in_verdict"] and c["handle"] != keeper]
    return {
        "title": f"{verb}: {name}",
        "summary": f"{group['summary']}.\n\nCopies:\n" + "\n".join(lines) + f"\n\n{HANDS_OFF}",
        "evidence": [c["handle"] for c in group["copies"]][:8],
        "proposed_action": steps[0],
        "risk": "medium" if group["status"] == "diverged" else "low",
        "effort": "medium" if group["status"] == "diverged" or len(others) > 2 else "low",
        "action_plan": {
            "canonical_target": f"Keep {keeper}" if keeper else "Choose the copy to keep",
            "merge_sources": others,
            "concrete_steps": [*steps, f"Run `{_SCAN_COMMAND}` again to confirm the group is gone or in step."],
            "risks": ["A copy may hold work the scan cannot see: ignored files, other branches' uncommitted "
                      "changes, or same-size files in a metadata root that were not opened.",
                      "Archiving the wrong copy loses its local-only work."],
            "acceptance_criteria": ["The kept copy has every commit and file the others held.",
                                    "The other copies are archived or deliberately dismissed in the cockpit."],
            "rollback_note": "Archive copies rather than delete them until the next copy scan shows nothing missing.",
            "open_questions": [] if group["owner_current"] else [f"Is {keeper} the copy you want to keep?"],
            "proposed_action": steps[0],
        },
        "working_copy": {"fingerprint": group["fingerprint"], "status": group["status"], "keeper": keeper},
    }


def _iso(ns: int) -> str | None:
    return datetime.fromtimestamp(ns / 1e9, tz=timezone.utc).isoformat(timespec="seconds") if ns else None
