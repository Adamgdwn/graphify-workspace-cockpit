"""The light check: "I'm starting work here; does this folder have copies elsewhere?"

Run when an agent session starts (owner decision, 2026-12-07). It finds the
folder in the stored copy inventory, then reads the live git state of only
that folder's copies: branch, commits not yet pushed and uncommitted changes.
Everything else comes from the last copy scan. The caller refreshes the scan
when it is older than a limit; nothing runs in the background.

Read-only: git runs with optional locks off, and metadata roots are never
touched by git. Nothing is moved, merged or deleted.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath
from typing import Sequence
from urllib.request import pathname2url

from . import working_copies as wc
from .working_copy_status import parse_status

_CASE_BLIND = sys.platform in ("win32", "darwin")  # the default file systems there ignore case


def _key(text: str) -> str:
    return text.casefold() if _CASE_BLIND else text


@dataclass(frozen=True)
class Place:
    root: wc.Root
    rel: str  # "/" separated, relative to the root; "" for the root itself


def locate(roots: Sequence[wc.Root], folder: Path) -> Place | None:
    """The root holding the folder, and the folder's path inside it; the most specific root wins."""
    target = _key(os.path.normpath(os.path.abspath(folder)))
    best: Place | None = None
    for root in roots:
        base = _key(os.path.normpath(os.path.abspath(root.path)))
        if target == base:
            rel = ""
        elif target.startswith(base.rstrip(os.sep) + os.sep):
            rel = target[len(base.rstrip(os.sep)) + 1:].replace(os.sep, "/")
        else:
            continue
        if best is None or len(str(root.path)) > len(str(best.root.path)):
            best = Place(root, rel)
    return best


def inventory_age(inventory: Path, now: datetime) -> timedelta | None:
    """How long ago the stored copy scan ran, or None when there is no readable scan."""
    conn = _open(inventory)
    if conn is None:
        return None
    try:
        row = conn.execute("SELECT value FROM scan_meta WHERE key = 'scanned_at'").fetchone()
    except sqlite3.Error:
        return None
    finally:
        conn.close()
    try:
        return now - datetime.fromisoformat(row[0]) if row else None
    except ValueError:
        return None


def needs_refresh(inventory: Path, now: datetime, limit: timedelta) -> bool:
    age = inventory_age(inventory, now)
    return age is None or age > limit


@dataclass(frozen=True)
class Group:
    handle: str  # this folder's handle in the inventory (it, or the project folder containing it)
    status: str
    summary: str
    current: str | None
    copies: list[dict]


def find_group(inventory: Path, place: Place) -> Group | None:
    """The stored copy group of the folder, or of the project folder that contains it."""
    conn = _open(inventory)
    if conn is None:
        return None
    try:
        rows = conn.execute("SELECT status, summary, detail FROM copy_status").fetchall()
    except sqlite3.Error:
        return None
    finally:
        conn.close()
    prefix = _key(f"{place.root.label}:")
    target = _key(place.rel)
    best: tuple[int, Group] | None = None
    for status, summary, detail_text in rows:
        detail = json.loads(detail_text)
        for copy in detail["copies"]:
            handle = copy["handle"]
            if not _key(handle).startswith(prefix):
                continue
            rel = _key(handle[len(prefix):])
            if rel == target or (rel and target.startswith(rel + "/")):
                if best is None or len(rel) > best[0]:
                    best = (len(rel), Group(handle, status, summary, detail.get("current"), detail["copies"]))
    return best[1] if best else None


def live_state(path: Path, git: wc.GitRunner) -> str:
    """Branch, unpushed commits and uncommitted changes now, in words; read-only."""
    if not path.is_dir():
        return "folder not found"
    if not (path / ".git").exists():
        return "not a git folder"
    branch = (git(path, ["symbolic-ref", "-q", "--short", "HEAD"]) or "").strip() or "detached HEAD"
    status = git(path, ["status", "--porcelain=v1", "-z", "--untracked-files=normal"])
    if status is None:
        return "git could not read it"
    unpushed = (git(path, ["rev-list", "--count", "@{upstream}..HEAD"]) or "").strip()
    parts = [f"branch {branch}"]
    parts.append(f"{unpushed} unpushed" if unpushed.isdigit() and unpushed != "0"
                 else "no upstream" if not unpushed.isdigit() else "pushed")
    changes = len(parse_status(status))
    parts.append(f"{changes} uncommitted" if changes else "clean")
    return ", ".join(parts)


def check(roots: Sequence[wc.Root], inventory: Path, folder: Path, now: datetime,
          git: wc.GitRunner = wc.run_git) -> list[str]:
    """The light check's lines. Empty when the folder is outside every root or has no recorded copies."""
    place = locate(roots, folder)
    if place is None:
        return []
    group = find_group(inventory, place)
    if group is None:
        return []
    age = inventory_age(inventory, now)
    scanned = f"scan {_age_text(age)} old" if age is not None else "scan age unknown"
    lines = [f"Light check: this folder has {len(group.copies) - 1} other "
             f"{'copy' if len(group.copies) == 2 else 'copies'} ({group.status}; {scanned}).",
             f"  {group.summary}"]
    by_label = {root.label: root for root in roots}
    for copy in group.copies:
        label, _, rel = copy["handle"].partition(":")
        root = by_label.get(label)
        marks = [mark for mark, on in (("this folder", copy["handle"] == group.handle),
                                       ("current", copy["handle"] == group.current)) if on]
        tag = f" [{', '.join(marks)}]" if marks else ""
        if root is None:
            state = "root no longer configured"
        elif root.mode != "full":
            state = "metadata root, not opened"
        else:
            state = live_state(root.path / PurePosixPath(rel) if rel else root.path, git)
        lines.append(f"  - {copy['handle']}{tag}: {state}")
    lines.append("  Details: the cockpit's Working Copies view. The check only reports; moving, merging and "
                 "deleting copies stay with the owner.")
    return lines


def _age_text(age: timedelta) -> str:
    hours = age.total_seconds() / 3600
    return f"{hours:.0f} h" if hours < 48 else f"{hours / 24:.0f} days"


def _open(path: Path) -> sqlite3.Connection | None:
    if not path.is_file():
        return None
    return sqlite3.connect(f"file:{pathname2url(str(path.resolve()))}?mode=ro", uri=True)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)
