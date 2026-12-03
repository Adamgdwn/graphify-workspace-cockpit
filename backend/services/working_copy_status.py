"""Which copy is current, and how copies differ (Chunk 11, slice 11b).

After the copy scan groups the copies of a project (``working_copies``), this
compares the copies in each group, two at a time.

- Two git copies in full roots are compared by commits. A copy's own work is
  every commit on its ``HEAD`` or a local branch (``git rev-list HEAD
  --branches``). The other copy has that work when it holds the commit on any
  branch, its remote-tracking branches included: a commit it has only fetched
  is still safe there. Comparing every branch, not only the one checked out,
  means a copy on a feature branch is still compared with a copy on ``main``.
  Nothing is fetched, so nothing is written.
  Uncommitted changes come from ``git status`` with optional locks off, so the
  index is not refreshed.
- Any other pair (a copy without git, a copy whose git cannot be read, or a
  copy in a metadata root) is compared by file listing: files only in one
  copy, and files in both that differ, with the newer side by modified time.
  A file differs when its size differs or, when both copies are in full
  roots, its contents hash differently. In a metadata root a file with the
  same size and a different time is counted as unconfirmed, because nothing
  there is opened to check it.
- A path only in one copy does not count when the other copy is a full-root
  git folder whose ignore rules exclude it (build output, local state). That
  is asked with ``git check-ignore``, run in the full-root folder only.

Linked worktrees of one repository share its commits, so one copy stands for
each repository in the verdict: its main checkout, or else its newest
worktree. The other worktrees are listed with their branch and uncommitted
changes, and left out of the verdict.

A copy has work another lacks when it has commits, uncommitted changes, files
or newer versions the other does not. The current copy is the one that no
other copy has work over. When several qualify, a git copy is preferred over
a plain folder, a full root over a metadata root, then the newest change.
When none qualifies the group is diverged, and diverged groups are listed
first.
"""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from itertools import combinations
from pathlib import Path, PurePosixPath
from typing import Literal

from . import findings as fs
from . import working_copies as wc

MAX_COMMITS = 200_000  # beyond this, a copy is compared by its files instead
MAX_PAIR_HASHES = 500  # same-size files with different times hashed per pair; the rest are unconfirmed
EXAMPLES = 3  # paths named in one line of the report

Basis = Literal["commits", "files"]
Status = Literal["diverged", "stale copies", "in step"]
_STATUS_ORDER = {"diverged": 0, "stale copies": 1, "in step": 2}

Hasher = Callable[[Path], "str | None"]


# -------------------------------------------------------------- git state


@dataclass(frozen=True)
class GitState:
    repository: str  # the shared git directory: linked worktrees of one repository have the same one
    branch: str | None  # the branch checked out; None when HEAD is detached
    commits: frozenset[str]  # this copy's own work: every commit on HEAD or a local branch
    known: frozenset[str]  # those, and the commits on its remote-tracking branches (as last fetched)
    last_commit_ns: int
    unpushed: int | None  # commits on HEAD that its upstream (as last fetched) lacks; None without an upstream
    changes: tuple[str, ...]  # uncommitted paths: changed, added, deleted or untracked and not ignored


def git_state(folder: wc.Folder, git: wc.GitRunner) -> GitState | None:
    """The copy's commits, branch and uncommitted changes, or None when it is compared by files."""
    if folder.kind != "git" or folder.root.mode != "full" or not folder.identity.readable:
        return None
    local = git(folder.path, ["rev-list", "HEAD", "--branches"])
    fetched = git(folder.path, ["rev-list", "--remotes"])
    common = git(folder.path, ["rev-parse", "--path-format=absolute", "--git-common-dir"])
    last = (git(folder.path, ["log", "-1", "--format=%ct", "HEAD"]) or "").strip()
    status = git(folder.path, ["status", "--porcelain=v1", "-z", "--untracked-files=all"])
    if local is None or fetched is None or not common or status is None or not last.isdigit():
        return None
    commits, remote = frozenset(local.split()), frozenset(fetched.split())
    if len(commits | remote) > MAX_COMMITS:
        return None
    branch = (git(folder.path, ["symbolic-ref", "-q", "--short", "HEAD"]) or "").strip() or None
    unpushed = (git(folder.path, ["rev-list", "--count", "@{upstream}..HEAD"]) or "").strip()
    return GitState(os.path.normcase(os.path.realpath(common.strip())), branch, commits, commits | remote,
                    int(last) * 1_000_000_000, int(unpushed) if unpushed.isdigit() else None, parse_status(status))


def parse_status(text: str) -> tuple[str, ...]:
    """Paths from ``git status --porcelain=v1 -z``. A rename's original path is skipped; secret-like names too."""
    paths: list[str] = []
    parts = iter(text.split("\0"))
    for entry in parts:
        if len(entry) < 4:
            continue
        if entry[0] in "RC":
            next(parts, None)  # the path it was renamed or copied from
        path = entry[3:]
        if not fs._SECRET_NAME.search(PurePosixPath(path).name):
            paths.append(path)
    return tuple(sorted(paths))


def newest_change(folder: wc.Folder, state: GitState | None) -> int:
    """The last commit or uncommitted edit for a git copy; the newest file time otherwise.

    A fresh clone's files all carry the clone time, so for git copies the commit time is the better clock.
    """
    if state is None:
        return folder.newest_mtime_ns
    edits = [folder.files[path].mtime_ns for path in state.changes if path in folder.files]
    return max([state.last_commit_ns, *edits])


# ------------------------------------------------------------------ pairs


@dataclass(frozen=True)
class Side:
    """The work one copy of a pair has that the other lacks."""

    commits: int = 0  # commits on this copy's branches the other lacks
    uncommitted: int = 0  # this copy's uncommitted changes (commit comparisons only)
    only: tuple[str, ...] = ()  # files only in this copy (file comparisons)
    newer: tuple[str, ...] = ()  # files in both that differ, newer here (file comparisons)

    @property
    def work(self) -> int:
        return self.commits + self.uncommitted + len(self.only) + len(self.newer)


@dataclass(frozen=True)
class PairDiff:
    a: int  # indices into the scan's folders
    b: int
    basis: Basis
    sides: tuple[Side, Side]
    unconfirmed: int = 0  # same size, different time, contents not checked

    def side(self, index: int) -> Side:
        return self.sides[0] if index == self.a else self.sides[1]

    def work(self, index: int) -> int:
        """How much work the copy at ``index`` has that the other lacks."""
        return self.side(index).work


def compare_pair(folders: Sequence[wc.Folder], a: int, b: int, states: dict[int, GitState],
                 git: wc.GitRunner, hasher: Hasher) -> PairDiff:
    sa, sb = states.get(a), states.get(b)
    if sa is not None and sb is not None and sa.known & sb.known:
        return PairDiff(a, b, "commits", (Side(len(sa.commits - sb.known), len(sa.changes)),
                                          Side(len(sb.commits - sa.known), len(sb.changes))))
    fa, fb = folders[a], folders[b]
    only_a = _not_ignored(fb, sorted(fa.files.keys() - fb.files.keys()), b in states, git)
    only_b = _not_ignored(fa, sorted(fb.files.keys() - fa.files.keys()), a in states, git)
    changed, unconfirmed = _changed(fa, fb, hasher)
    newer_a = tuple(path for path in changed if fa.files[path].mtime_ns >= fb.files[path].mtime_ns)
    newer_b = tuple(path for path in changed if fb.files[path].mtime_ns >= fa.files[path].mtime_ns)
    return PairDiff(a, b, "files", (Side(only=only_a, newer=newer_a), Side(only=only_b, newer=newer_b)), unconfirmed)


def _not_ignored(judge: wc.Folder, paths: list[str], readable_git: bool, git: wc.GitRunner) -> tuple[str, ...]:
    """Drop the paths a full-root git copy's ignore rules exclude; it would never list them itself."""
    if not paths or not readable_git:
        return tuple(paths)
    out = git(judge.path, ["check-ignore", "-z", "--stdin"], stdin="\0".join(paths) + "\0")
    ignored = set((out or "").split("\0"))
    return tuple(path for path in paths if path not in ignored)


def _changed(fa: wc.Folder, fb: wc.Folder, hasher: Hasher) -> tuple[list[str], int]:
    """Paths in both copies whose contents differ, and how many same-size files could not be checked."""
    changed: list[str] = []
    unconfirmed = hashed = 0
    both_full = fa.root.mode == fb.root.mode == "full"
    for path in sorted(fa.files.keys() & fb.files.keys()):
        ia, ib = fa.files[path], fb.files[path]
        if ia.size != ib.size:
            changed.append(path)
        elif ia.mtime_ns == ib.mtime_ns:
            continue
        elif not both_full or ia.cloud_only or ib.cloud_only or ia.size > wc.MAX_HASH_BYTES or hashed >= MAX_PAIR_HASHES:
            unconfirmed += 1
        else:
            hashed += 1
            x, y = hasher(fa.path / path), hasher(fb.path / path)
            if x is None or y is None:
                unconfirmed += 1
            elif x != y:
                changed.append(path)
    return changed, unconfirmed


# ----------------------------------------------------------------- groups


@dataclass(frozen=True)
class GroupStatus:
    status: Status
    current: int | None  # the current copy's folder index; None when diverged
    members: tuple[int, ...]
    pool: tuple[int, ...]  # the copies in the verdict: one per repository, and every copy compared by files
    pairs: tuple[PairDiff, ...]  # every pair within the pool
    states: dict[int, GitState]
    newest: dict[int, int]  # newest change per copy, nanoseconds

    def pair(self, a: int, b: int) -> PairDiff:
        return next(p for p in self.pairs if {p.a, p.b} == {a, b})

    def behind(self, copy: int) -> list[int]:
        """Copies in the verdict that lack work this copy has."""
        return [o for o in self.pool if o != copy and self.pair(copy, o).work(copy)]

    def contenders(self) -> list[int]:
        """Copies that could be current: no other copy in the verdict has work they lack."""
        return [m for m in self.pool if not any(m in self.behind(copy) for copy in self.pool if copy != m)]

    def holders(self) -> list[int]:
        """Copies with work at least one other copy lacks."""
        return [m for m in self.pool if self.behind(m)]

    def worktrees(self) -> list[int]:
        """Linked worktrees left out of the verdict: another copy stands for their repository."""
        return [m for m in self.members if m not in self.pool]

    def summary(self, folders: Sequence[wc.Folder]) -> str:
        if self.current is None:
            text = f"Diverged: no copy has all the work; {len(self.holders())} copies have work another lacks"
        elif self.status == "stale copies":
            behind = len(self.behind(self.current))
            text = f"Current: {folders[self.current].handle}; {behind} cop{'y is' if behind == 1 else 'ies are'} behind it"
        elif len(self.pool) > 1:
            text = f"In step: no copy has work {folders[self.current].handle} lacks"
        else:
            text = f"Current: {folders[self.current].handle}"
        extra = len(self.worktrees())
        return text + (f"; plus {extra} linked worktree{'s' if extra > 1 else ''}" if extra else "")


def group_status(folders: Sequence[wc.Folder], group: wc.CopyGroup, states: dict[int, GitState],
                 git: wc.GitRunner = wc.run_git, hasher: Hasher = wc.hash_file) -> GroupStatus:
    newest = {m: newest_change(folders[m], states.get(m)) for m in group.members}
    mine = {m: s for m, s in states.items() if m in group.members}

    def rank(m: int) -> tuple:
        return (m not in mine, folders[m].identity.worktree, folders[m].root.mode == "metadata", -newest[m],
                folders[m].handle)

    pool = _one_per_repository(group.members, mine, rank)
    pairs = tuple(compare_pair(folders, a, b, mine, git, hasher) for a, b in combinations(pool, 2))
    draft = GroupStatus("in step", None, group.members, pool, pairs, mine, newest)
    candidates = draft.contenders()
    if not candidates:
        return replace(draft, status="diverged")
    current = min(candidates, key=rank)
    return replace(draft, status="stale copies" if draft.behind(current) else "in step", current=current)


def _one_per_repository(members: Sequence[int], states: dict[int, GitState],
                        rank: Callable[[int], tuple]) -> tuple[int, ...]:
    """Every copy compared by files, and the best-ranked copy of each git repository."""
    chosen: dict[str, int] = {}
    for m in members:
        if m in states:
            best = chosen.get(states[m].repository)
            chosen[states[m].repository] = m if best is None or rank(m) < rank(best) else best
    keep = set(chosen.values()) | {m for m in members if m not in states}
    return tuple(m for m in members if m in keep)


def assess(result: wc.CopyScan, git: wc.GitRunner = wc.run_git, hasher: Hasher = wc.hash_file) -> list[GroupStatus]:
    """One status per copy group, in the scan's group order. Git runs only in grouped full-root git folders."""
    grouped = sorted({m for group in result.groups for m in group.members})
    states = {m: state for m in grouped if (state := git_state(result.folders[m], git)) is not None}
    return [group_status(result.folders, group, states, git, hasher) for group in result.groups]


def attention_order(statuses: Sequence[GroupStatus]) -> list[int]:
    """Group positions with diverged groups first, then groups with stale copies, then groups in step."""
    return sorted(range(len(statuses)), key=lambda i: (_STATUS_ORDER[statuses[i].status], i))


def with_summary(finding: fs.Finding, status: GroupStatus, folders: Sequence[wc.Folder]) -> fs.Finding:
    return replace(finding, detail=f"{status.summary(folders)}. {finding.detail}")


# ----------------------------------------------------------------- report


def describe(folders: Sequence[wc.Folder], status: GroupStatus) -> list[str]:
    """Lines for the command line: the verdict, one line per copy, then the differences that matter."""
    lines = [f"[{status.status}] {status.summary(folders)}"]
    order = sorted(status.members, key=lambda m: (m != status.current, m not in status.pool, -status.newest[m],
                                                   folders[m].handle))
    for m in order:
        mark = "*" if m == status.current else (" " if m in status.pool else "~")
        lines.append(f"  {mark} {_copy_line(folders[m], status.states.get(m), status.newest[m])}")
    for pair in _pairs_to_show(status):
        for this, other in ((pair.a, pair.b), (pair.b, pair.a)):
            if pair.work(this):
                lines.append(f"    {folders[this].handle} has {work_text(side_dict(pair.side(this)))} that "
                             f"{folders[other].handle} lacks")
        if pair.unconfirmed:
            lines.append(f"    {folders[pair.a].handle} and {folders[pair.b].handle}: {pair.unconfirmed} files with "
                         f"the same size and another time, not opened to check")
    return lines


def _pairs_to_show(status: GroupStatus) -> list[PairDiff]:
    """Against the current copy when there is one; every pair in the verdict when the group is diverged."""
    if status.current is None:
        return list(status.pairs)
    return [status.pair(status.current, m) for m in status.pool if m != status.current]


def _copy_line(folder: wc.Folder, state: GitState | None, newest: int) -> str:
    parts = [f"git {state.branch or 'detached HEAD'}" if state else ("git, not read" if folder.kind == "git" else "files")]
    if folder.identity.worktree:
        parts.append("linked worktree")
    if folder.root.mode == "metadata":
        parts.append("metadata only")
    parts.append(f"newest change {_when(newest)}")
    if state and state.changes:
        parts.append(f"{len(state.changes)} uncommitted")
    if state and state.unpushed:
        parts.append(f"{state.unpushed} not pushed")
    return f"{folder.handle}  ({', '.join(parts)})"


def side_dict(side: Side) -> dict:
    """One side of a pair as stored: commits, uncommitted changes, files only here, newer versions."""
    return {"commits": side.commits, "uncommitted": side.uncommitted, "only": list(side.only),
            "newer": list(side.newer)}


def work_text(side: dict) -> str:
    """One side's work from its stored form, such as "2 commits, 3 files only here (a, b, c)"; empty for none."""
    parts = [_count(side["commits"], "commit", "commits"),
             _count(side["uncommitted"], "uncommitted change", "uncommitted changes"),
             _paths_text(side["only"], "file only here", "files only here"),
             _paths_text(side["newer"], "newer version", "newer versions")]
    return ", ".join(part for part in parts if part)


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}" if n else ""


def path_examples(paths: Sequence[str]) -> str:
    more = f", +{len(paths) - EXAMPLES} more" if len(paths) > EXAMPLES else ""
    return f"{', '.join(paths[:EXAMPLES])}{more}"


def _paths_text(paths: Sequence[str], one: str, many: str) -> str:
    return f"{_count(len(paths), one, many)} ({path_examples(paths)})" if paths else ""


def _when(ns: int) -> str:
    return datetime.fromtimestamp(ns / 1e9).strftime("%Y-%m-%d %H:%M") if ns else "unknown"


# ---------------------------------------------------------------- storage


STATUS_SCHEMA = """
CREATE TABLE IF NOT EXISTS copy_status (
    fingerprint TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    current_handle TEXT,
    summary TEXT NOT NULL,
    detail TEXT NOT NULL
);
"""


def write_statuses(conn: sqlite3.Connection, result: wc.CopyScan, statuses: Sequence[GroupStatus]) -> None:
    """Replace the stored comparisons in the copy inventory, keyed by each group's finding fingerprint."""
    conn.executescript(STATUS_SCHEMA)
    rows = [(finding.fingerprint, status.status,
             None if status.current is None else result.folders[status.current].handle,
             status.summary(result.folders), json.dumps(as_dict(result.folders, status), sort_keys=True))
            for finding, status in zip(result.findings(), statuses, strict=True)]
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute("DELETE FROM copy_status")
        conn.executemany("INSERT INTO copy_status(fingerprint, status, current_handle, summary, detail) "
                         "VALUES (?, ?, ?, ?, ?)", rows)
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def as_dict(folders: Sequence[wc.Folder], status: GroupStatus) -> dict:
    """The comparison as stored for the cockpit (slice 11d) and for change attribution (slice 11c)."""
    def copy(m: int) -> dict:
        state = status.states.get(m)
        return {"handle": folders[m].handle, "mode": folders[m].root.mode, "kind": folders[m].kind,
                "worktree": folders[m].identity.worktree, "in_verdict": m in status.pool,
                "newest_change_ns": status.newest[m], "branch": state.branch if state else None,
                "unpushed": state.unpushed if state else None, "uncommitted": list(state.changes) if state else []}

    return {"status": status.status,
            "current": None if status.current is None else folders[status.current].handle,
            "copies": [copy(m) for m in status.members],
            "pairs": [{"a": folders[p.a].handle, "b": folders[p.b].handle, "basis": p.basis,
                       "a_has": side_dict(p.sides[0]), "b_has": side_dict(p.sides[1]), "unconfirmed": p.unconfirmed}
                      for p in status.pairs]}
