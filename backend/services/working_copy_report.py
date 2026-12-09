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

from . import release_comparison as release
from . import working_copies as wc
from .stale_comparison import file_age
from .working_copy_authors import who_text
from .working_copy_status import path_examples

_STATUS_ORDER = {"diverged": 0, "stale copies": 1, "in step": 2}
_SCAN_COMMAND = "python -m backend.lookup copies scan"
HANDS_OFF = "The cockpit only reports: moving, merging and deleting copies stay with you."


def load_reviews(path: Path) -> dict[str, dict]:
    """The owner's reviews of copy groups and overlap findings, by fingerprint; empty when none are saved."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(k): v for k, v in data.items() if isinstance(v, dict)} if isinstance(data, dict) else {}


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
        distributions = release.distribution_handles(conn)
        authors: dict[str, dict[str, dict]] = defaultdict(dict)
        for fingerprint, handle, detail in conn.execute("SELECT fingerprint, handle, detail FROM copy_authors"):
            authors[fingerprint][handle] = json.loads(detail)
    except sqlite3.OperationalError:
        return {"status": "not_scanned", "groups": [],
                "reason": f"the copy inventory is from an older scan; run: {_SCAN_COMMAND}"}
    finally:
        conn.close()
    groups = [group_view(fingerprint, summary, json.loads(detail), authors.get(fingerprint, {}),
                         reviews.get(fingerprint, {}), distributions) for fingerprint, summary, detail in rows]
    groups.sort(key=lambda g: (not g["needs_attention"], _STATUS_ORDER.get(g["status"], 9), g["keeper"] or ""))
    return {"status": "ok", "reason": None, "scanned_at": meta.get("scanned_at"), "groups": groups,
            "attention": sum(1 for g in groups if g["needs_attention"])}


def find_group(index_file: Path, fingerprint: str, reviews: dict[str, dict]) -> dict | None:
    return next((g for g in copy_report(index_file, reviews)["groups"] if g["fingerprint"] == fingerprint), None)


def group_view(fingerprint: str, summary: str, detail: dict, authors: dict[str, dict], review: dict,
               distributions: set[str]) -> dict:
    handles = [copy["handle"] for copy in detail["copies"]]
    owner = review.get("current_copy") if review.get("current_copy") in handles else None
    dismissed = [h for h in review.get("dismissed_copies") or [] if h in handles]
    chosen = owner or detail["current"]
    packages = distributions.intersection(handles)
    keeper = chosen or suggested_keeper(detail, packages)
    status = review.get("status") or "untriaged"
    reference = next((copy for copy in detail["copies"] if copy["handle"] == keeper), None)
    pairs = {}
    for pair in detail["pairs"]:
        if pair["a"] == keeper:
            pairs[pair["b"]] = pair
        elif pair["b"] == keeper:
            pairs[pair["a"]] = pair
    copies = [copy_view(copy, pairs.get(copy["handle"]), reference, chosen is None, authors.get(copy["handle"]), dismissed, packages)
              for copy in detail["copies"]]
    if packages:
        summary, steps = release_review(copies, keeper)
    else:
        steps = next_steps(copies, keeper, suggested=chosen is None and detail["status"] == "diverged")
    git_steps = git_review_steps(copies)
    steps = [] if status == "dismissed" else [*git_steps, *steps]
    return {
        "fingerprint": fingerprint, "status": detail["status"], "summary": summary,
        "computed_current": detail["current"], "owner_current": owner, "keeper": keeper,
        "review_status": status, "recommendation_id": review.get("recommendation_id"),
        "dismissed_copies": dismissed,
        "copies": copies, "release_comparison": bool(packages),
        "next_steps": steps,
        "needs_attention": bool(steps) and status not in ("dismissed", "task-created"),
    }


def suggested_keeper(detail: dict, packages: set[str]) -> str | None:
    """Prefer a full root, then a Git checkout or source tree before a distribution, then the newest change."""
    candidates = [c for c in detail["copies"] if c["in_verdict"]]
    best = min(candidates, key=lambda c: (c["mode"] == "metadata", c["kind"] != "git", c["handle"] in packages,
                                          -c["newest_change_ns"],
                                          c["handle"]), default=None)
    return best["handle"] if best else None


def _role(copy: dict, keeper: str | None, open_choice: bool, dismissed: list[str],
          has: release.SideEvidence, lacks: release.SideEvidence, distribution: bool) -> str:
    handle = copy["handle"]
    if not copy["in_verdict"]:
        return "worktree"
    if handle in dismissed:
        return "dismissed"
    if handle == keeper:
        return "suggested" if open_choice else "current"
    if has.work:
        return "holds work"
    if distribution:
        return "release package"
    if lacks.work:
        return "behind"
    return "source tree" if has.omitted else "in step"


def copy_view(copy: dict, pair: dict | None, reference: dict | None, open_choice: bool, authors: dict | None,
              dismissed: list[str], packages: set[str]) -> dict:
    handle = copy["handle"]
    keeper = reference["handle"] if reference else None
    age = file_age(pair, copy, reference, packages) if pair and reference else None
    has = lacks = None
    if pair:
        has, lacks = pair["a_has"], pair["b_has"]
        if handle == pair["b"]:
            has, lacks = lacks, has
        if age and age["same_time"]:
            tied = set(age["same_time"])
            has = {**has, "newer": [path for path in has["newer"] if path not in tied]}
            lacks = {**lacks, "newer": [path for path in lacks["newer"] if path not in tied]}
    distribution = handle in packages
    here = release.explain_side(has, distribution=distribution,
                                peer_distribution=keeper in packages, release_group=bool(packages))
    there = release.explain_side(lacks, distribution=keeper in packages,
                                 peer_distribution=distribution, release_group=bool(packages))
    role = _role(copy, keeper, open_choice, dismissed, here, there, distribution)
    if age and age["same_time"] and role in ("in step", "behind"):
        role = "holds work"
    return {
        "handle": handle, "mode": copy["mode"], "kind": copy["kind"], "worktree": copy["worktree"],
        "in_verdict": copy["in_verdict"], "branch": copy["branch"], "unpushed": copy["unpushed"],
        "uncommitted": len(copy["uncommitted"]), "newest_change": _iso(copy["newest_change_ns"]),
        "role": role, "release_package": distribution, "compared": pair is not None,
        "comparison_basis": pair["basis"] if pair else None, "file_age": age,
        "has": here.description(), "lacks": there.description(),
        "source_paths": {**{f"{key}_here": paths for key, paths in here.more_paths.items()},
                         **{f"{key}_in_keeper": paths for key, paths in there.more_paths.items()}},
        "review_here": here.work, "review_in_keeper": there.work,
        "absent_from_kept_release": here.omitted,
        "uncommitted_examples": path_examples(copy["uncommitted"]),
        "unconfirmed": pair["unconfirmed"] if pair else 0,
        "who": who_text(authors) if authors else "",
    }


def git_review_steps(copies: list[dict]) -> list[str]:
    steps = []
    for copy in copies:
        if copy["role"] == "dismissed":
            continue
        handle, ahead = copy["handle"], copy["unpushed"]
        if ahead:
            steps.append(f"Review {handle} before pushing. Its checked-out branch was {ahead} "
                         f"commit{'s' if ahead != 1 else ''} ahead of its recorded upstream at scan time.")
        if copy["uncommitted"]:
            steps.append(f"Review the uncommitted changes in {handle} ({copy['uncommitted_examples']}).")
    return steps


def release_review(copies: list[dict], keeper: str | None) -> tuple[str, list[str]]:
    packages = sum(c["release_package"] for c in copies)
    comparisons = [c for c in copies if c["compared"] and c["role"] not in ("dismissed", "worktree")]
    differing = sum(bool(c["review_here"] or c["review_in_keeper"] or (c["file_age"] and c["file_age"]["same_time"]))
                    for c in comparisons)
    summary = (f"{packages} likely Python source distribution{'s' if packages != 1 else ''}. "
               f"{differing} comparison{'s' if differing != 1 else ''} with the kept copy "
               f"{'shows' if differing == 1 else 'show'} source or Git differences.")
    ahead = sum(bool(c["unpushed"]) for c in copies if c["role"] != "dismissed")
    if ahead:
        summary += (f" {ahead} checkouts were ahead of their recorded upstreams." if ahead > 1
                    else " One checkout was ahead of its recorded upstream.")
    steps = []
    for copy in comparisons:
        handle = copy["handle"]
        if copy["review_here"]:
            steps.append(f"Review {handle} against {keeper}. This copy has {copy['review_here']}.")
        if copy["review_in_keeper"]:
            steps.append(f"Review {keeper} against {handle}. The kept copy has {copy['review_in_keeper']}.")
        if copy["file_age"] and copy["file_age"]["same_time"]:
            steps.append(f"Compare the different files with matching modification times in {handle} and {keeper}.")
        if copy["absent_from_kept_release"]:
            steps.append(f"Check the intended release contents before using {keeper} as the reference. "
                         f"{handle} has {copy['absent_from_kept_release']}.")
        if copy["unconfirmed"]:
            steps.append(f"Check {copy['unconfirmed']} unconfirmed file comparisons between {handle} and {keeper}.")
    return summary, steps


def next_steps(copies: list[dict], keeper: str | None, suggested: bool) -> list[str]:
    """What to do with each copy, relative to the copy to keep. Dismissed copies and worktrees are left alone."""
    if keeper is None:
        return []
    steps = []
    if suggested:
        steps.append(f"Choose the copy to keep and mark it current. Suggested: {keeper}.")
    for copy in copies:
        handle = copy["handle"]
        if handle == keeper or not copy["in_verdict"] or copy["role"] == "dismissed":
            continue
        if not copy["compared"]:
            steps.append(f"Compare {handle} with {keeper} directly. The scan has no comparison for this pair.")
        elif copy["file_age"]:
            if copy["has"] or copy["lacks"] or copy["file_age"]["same_time"] or copy["unconfirmed"]:
                steps.append(f"Review the file differences between {handle} and {keeper} before choosing which to keep.")
        elif copy["unpushed"] or copy["uncommitted"]:
            if copy["has"]:
                steps.append(f"Compare the work in {handle} with {keeper} ({copy['has']}).")
        elif copy["has"]:
            steps.append(f"Compare the commits in {handle} with {keeper} ({copy['has']}).")
        else:
            steps.append(f"Review {handle} against {keeper}. Their recorded Git comparison shows no work unique to {handle}.")
    return steps


def copy_task(group: dict) -> dict:
    """The parts of a recommendation for one copy group: title, summary, evidence and action plan."""
    keeper = group["keeper"] or ""
    name = PurePosixPath(keeper.split(":", 1)[-1]).name or keeper
    lines = [f"- {c['handle']}: {c['role']}" + (f"; who: {c['who']}" if c["who"] else "") for c in group["copies"]]
    others = [c["handle"] for c in group["copies"] if c["in_verdict"] and c["handle"] != keeper]
    if group["release_comparison"]:
        title = f"Review release differences for {name}"
        steps = group["next_steps"] or ["Verify the expected contents of the release distribution."]
        plan = {
            "canonical_target": f"Compare with {keeper}", "merge_sources": [], "concrete_steps": steps,
            "acceptance_criteria": ["Account for source differences and local Git work.",
                                    "Confirm the expected release contents."],
            "risks": ["A source distribution can contain locally edited files."],
            "open_questions": [], "rollback_note": "This review only reads the saved comparison.",
        }
    elif any(c["comparison_basis"] == "files" for c in group["copies"]):
        title = f"Review overlapping copies of {name}"
        steps = group["next_steps"] or ["Compare the saved file evidence and choose which copies to keep."]
        plan = {
            "canonical_target": f"Compare with {keeper}", "merge_sources": [], "concrete_steps": steps,
            "acceptance_criteria": ["Review older versions and files unique to either copy before deciding."],
            "risks": ["A modification time can change when a file is copied."],
            "open_questions": [], "rollback_note": HANDS_OFF,
        }
    else:
        verb = {"diverged": "Fold diverged copies", "stale copies": "Archive stale copies"}.get(group["status"], "Tidy copies")
        title = f"{verb}: {name}"
        steps = group["next_steps"] or ["Review the copies and archive any you no longer need."]
        plan = {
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
        }
    return {
        "title": title,
        "summary": f"{group['summary'].rstrip('.')}.\n\nCopies:\n" + "\n".join(lines) + f"\n\n{HANDS_OFF}",
        "evidence": [c["handle"] for c in group["copies"]][:8],
        "proposed_action": steps[0], "action_plan": {**plan, "proposed_action": steps[0]},
        "risk": "medium" if group["status"] == "diverged" else "low",
        "effort": "medium" if group["status"] == "diverged" or len(others) > 2 else "low",
        "working_copy": {"fingerprint": group["fingerprint"], "status": group["status"], "keeper": keeper},
    }


def _iso(ns: int) -> str | None:
    return datetime.fromtimestamp(ns / 1e9, tz=timezone.utc).isoformat(timespec="seconds") if ns else None
