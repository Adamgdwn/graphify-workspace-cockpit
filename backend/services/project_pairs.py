"""Project pairs: where two projects line up, what one has that the other lacks, and notes.

Plan: "The map as a working tool", slice M5, as refined on 2026-12-09. The
overlap findings (Chunk 9) are one row per copied file or block, so one
decision about two projects can be hundreds of rows. This module groups them
by pair of projects and answers per pair.

How two projects relate, from git alone:

- ``same_project``: they share a GitHub address. They are copies of one
  project, which the copy scan and its stale-copy checks handle.
- ``copied``: they share a first commit, so one was started from the other.
  The suggested keeper is the side with more commits since they split.
- ``separate``: no shared history.

The owner can mark any pair as one replacing the other (and name the keeper),
or as separate; that choice is kept in the decisions file.

For a pair where one replaces the other, every file of the retiring project
is sorted: the same in both, moved (the same content at another path), newer
in the keeper, a change left behind (changed only in the retiring one),
changed in both, or only in the retiring one. Content is compared with line
endings and trailing spaces ignored. Each side is compared at the newest
version git knows: the fetched upstream when this copy is only behind it,
otherwise its own commit; work that exists only in this copy is listed
separately. Files group into areas taken from their folders, skipping
generic containers such as ``src`` and ``lib``.

For separate pairs, the answer is the stored overlap findings between them,
grouped by area. A plain folder (not a git repository, slice M2) has no
history to compare, so any pair with one is answered that way too.

Inside one project (slice M2): the stored findings whose every copy is in
that project, grouped by area the same way, listed apart from the pairs.

Nothing here writes to the projects; the only file written is the cockpit's
own decisions file.
"""

from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import subprocess
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Literal

from . import findings as fs
from . import working_copies as wc
from . import working_copy_status as wcs

Relation = Literal["same_project", "copied", "separate"]
OwnerRelation = Literal["replaces", "separate"]
Decision = Literal["take", "leave", "later", "one_copy", "keep_both", "ignore"]
FileState = Literal["same", "moved", "newer_in_keeper", "left_behind_change", "changed_in_both", "only_in_retiring"]

DECISIONS: tuple[str, ...] = ("take", "leave", "later", "one_copy", "keep_both", "ignore")
LINES_UP: frozenset[str] = frozenset({"same", "moved", "newer_in_keeper"})
MAX_MENTIONS = 3
MAX_SIMILAR = 3
MAX_LISTED = 200  # files listed per section; counts stay exact
GIT_TIMEOUT_S = 120

# Folders that hold code without naming a feature: skipped when naming an area.
GENERIC_DIRS = frozenset({
    "src", "source", "sources", "app", "apps", "lib", "libs", "components", "component", "pages", "packages",
    "backend", "frontend", "server", "client", "web", "internal", "pkg", "modules", "features", "services",
})
# Broad folders whose next level is the real topic: tests/e2e, docs/<bundle>, api/<route>.
BUCKET_DIRS = frozenset({"api", "docs", "doc", "tests", "test", "__tests__", "scripts", "e2e", "migrations"})
_HELD_OUT = re.compile(r"^\(.*\)$")  # Next.js route groups such as (dashboard) name no feature
# Areas that support features rather than being one: listed after the features.
SUPPORT_DIRS = frozenset({"tests", "test", "__tests__", "e2e", "scripts", "sql", "migrations", "supabase", "fixtures",
                          "tools", ".github", "ci"})


# --------------------------------------------------------------------- types


@dataclass(frozen=True)
class Ref:
    """The commit a side is compared at."""

    commit: str
    name: str  # "origin/main", "main" or "HEAD"
    behind: int = 0  # commits the upstream has that this copy lacks
    ahead: int = 0  # commits this copy has that the upstream lacks


@dataclass(frozen=True)
class Entry:
    key: str  # hash of the normalised text, or the blob id for anything else
    lines: int | None  # None for binary or oversized files
    category: Literal["code", "doc", "other", "binary"]


@dataclass
class Side:
    repo: str
    root: Path
    ref: Ref
    files: dict[str, Entry]
    docs: dict[str, str] = field(default_factory=dict)  # doc path -> text, for mentions
    first_commits: frozenset[str] = frozenset()
    primary_remote: str | None = None


class PairError(Exception):
    """A pair cannot be answered: an unknown project, or git could not be read."""


# ---------------------------------------------------------------- areas


def area_of(path: str) -> str:
    """The feature a file belongs to, from its folders: generic containers skipped, buckets kept with their topic."""
    parts = [p for p in PurePosixPath(path).parts[:-1] if not _HELD_OUT.match(p)]
    kept = list(parts)
    while kept and kept[0].lower() in GENERIC_DIRS:
        kept.pop(0)
    if not kept:
        return "/".join(parts) or "(top level)"
    if kept[0].lower() in BUCKET_DIRS and len(kept) > 1:
        return f"{kept[0]}/{kept[1]}"
    return kept[0]


def document_area(path: str) -> str:
    """A business document's area: its first two folders, since a document folder's top level is too broad."""
    parts = PurePosixPath(path).parts[:-1]
    return "/".join(parts[:2]) or "(top level)"


def role_of(area: str, category: str) -> Literal["feature", "support", "docs"]:
    """Whether an area is a feature, support for features (tests, scripts, migrations) or documents."""
    if category == "doc":
        return "docs"
    return "support" if area.split("/", 1)[0].lower() in SUPPORT_DIRS else "feature"


_ROLE_ORDER = {"feature": 0, "support": 1, "docs": 2}


# ------------------------------------------------------------------- git


def _git_text(root: Path, *args: str) -> str | None:
    return wc.run_git(root, ["-c", "core.quotePath=false", *args])


def _git_count(root: Path, *args: str) -> int:
    out = (_git_text(root, *args) or "").strip()
    return int(out) if out.isdigit() else 0


def compared_ref(root: Path) -> Ref:
    """The version with the most work: the fetched upstream when it holds more commits this copy lacks
    than the other way round, else HEAD. What the compared version lacks is listed as local work."""
    head = (_git_text(root, "rev-parse", "HEAD") or "").strip()
    if not head:
        raise PairError(f"git cannot read {root}")
    branch = (_git_text(root, "symbolic-ref", "-q", "--short", "HEAD") or "").strip() or "HEAD"
    upstream = (_git_text(root, "rev-parse", "--abbrev-ref", "@{upstream}") or "").strip()
    if not upstream:
        return Ref(head, branch)
    behind = _git_count(root, "rev-list", "--count", "HEAD..@{upstream}")
    ahead = _git_count(root, "rev-list", "--count", "@{upstream}..HEAD")
    if behind > ahead:
        return Ref((_git_text(root, "rev-parse", "@{upstream}") or head).strip(), upstream, behind, ahead)
    return Ref(head, branch, behind, ahead)


def commit_times(root: Path, commit: str) -> dict[str, int]:
    """Every commit reachable from ``commit``, with its commit time."""
    out = _git_text(root, "log", "--format=%H %ct", commit)
    if out is None:
        raise PairError(f"git cannot list the history of {root}")
    pairs = (line.split() for line in out.splitlines())
    return {parts[0]: int(parts[1]) for parts in pairs if len(parts) == 2 and parts[1].isdigit()}


def _listed(path: str) -> bool:
    """A tracked path worth comparing: not generated, not a lock file, never a likely secret."""
    pure = PurePosixPath(path)
    name = pure.name.lower()
    if any(part in fs.SKIP_DIRS for part in pure.parts[:-1]) or name in fs.SKIP_NAMES:
        return False
    return not (fs._SECRET_NAME.search(name) or fs._MINIFIED.search(name))


def tree_blobs(root: Path, commit: str) -> dict[str, str]:
    """path -> blob id for the files at ``commit`` (submodules and skipped paths left out)."""
    out = _git_text(root, "ls-tree", "-r", "-z", commit)
    if out is None:
        raise PairError(f"git cannot list the files of {root} at {commit[:8]}")
    blobs: dict[str, str] = {}
    for record in out.split("\0"):
        meta, _, path = record.partition("\t")
        fields = meta.split()
        if len(fields) == 3 and fields[1] == "blob" and _listed(path):
            blobs[path] = fields[2]
    return blobs


def read_blobs(root: Path, blob_ids: Iterable[str]) -> dict[str, bytes]:
    """Blob contents in one ``git cat-file --batch`` run."""
    wanted = sorted(set(blob_ids))
    if not wanted:
        return {}
    env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0"}
    try:
        done = subprocess.run(["git", "-C", str(root), "cat-file", "--batch"], input="\n".join(wanted).encode() + b"\n",
                              capture_output=True, timeout=GIT_TIMEOUT_S, env=env, check=True)
    except (OSError, subprocess.SubprocessError) as error:
        raise PairError(f"git cannot read file contents in {root}") from error
    return _parse_batch(done.stdout)


def _parse_batch(raw: bytes) -> dict[str, bytes]:
    found: dict[str, bytes] = {}
    at = 0
    while at < len(raw):
        end = raw.index(b"\n", at)
        header = raw[at:end].decode("ascii", "replace").split()
        at = end + 1
        if len(header) == 2 and header[1] == "missing":
            continue
        size = int(header[2])
        found[header[0]] = raw[at:at + size]
        at += size + 1
    return found


def normalised(raw: bytes) -> str | None:
    """Text as the overlap scan compares it, or None for binary or non-UTF-8 content."""
    if b"\0" in raw[:8192] or len(raw) > fs.MAX_FILE_BYTES:
        return None
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return "\n".join(line.rstrip() for line in text.replace("\r\n", "\n").split("\n"))


def git_blob_id(raw: bytes) -> str:
    """The id git gives these bytes, so a working file and a committed blob compare equal."""
    return hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest()


def entry_for(path: str, blob: str, raw: bytes | None) -> tuple[Entry, str | None]:
    text = normalised(raw) if raw is not None and fs.wanted_path(path) else None
    if text is None:
        return Entry(f"blob:{blob}", None, "binary" if raw is None or b"\0" in raw[:8192] else "other"), None
    category = fs.SourceFile("", path, "").category
    key = hashlib.sha1(text.encode("utf-8")).hexdigest()
    return Entry(key, text.count("\n") + 1, category), text


def read_side(repo: str, root: Path) -> Side:
    ref = compared_ref(root)
    blobs = tree_blobs(root, ref.commit)
    contents = read_blobs(root, (b for p, b in blobs.items() if fs.wanted_path(p)))
    side = Side(repo, root, ref, {})
    for path, blob in blobs.items():
        entry, text = entry_for(path, blob, contents.get(blob))
        side.files[path] = entry
        if text is not None and entry.category == "doc":
            side.docs[path] = text
    identity = wc.git_identity(root, wc.run_git)
    side.first_commits, side.primary_remote = identity.first_commits, identity.primary
    return side


def last_changes(root: Path, commit: str, paths: set[str]) -> dict[str, int]:
    """When each of ``paths`` last changed in the history of ``commit``."""
    if not paths:
        return {}
    out = _git_text(root, "log", "--format=%x01%ct", "--name-only", commit, "--", ".",
                    *(f":(exclude,glob)**/{name}/**" for name in sorted(fs.SKIP_DIRS)))
    when: dict[str, int] = {}
    current = 0
    for line in (out or "").splitlines():
        if line.startswith("\x01"):
            current = int(line[1:]) if line[1:].isdigit() else 0
        elif line in paths and line not in when:
            when[line] = current
    return when


# ------------------------------------------------------------- relation


def relation_from(primary_a: str | None, firsts_a: frozenset[str], primary_b: str | None,
                  firsts_b: frozenset[str]) -> Relation:
    """The one rule for how two projects relate: one GitHub address, a shared first commit, or neither."""
    if primary_a and primary_a == primary_b:
        return "same_project"
    return "copied" if firsts_a & firsts_b else "separate"


def detect_relation(a: Side, b: Side) -> Relation:
    return relation_from(a.primary_remote, a.first_commits, b.primary_remote, b.first_commits)


@dataclass(frozen=True)
class History:
    split: str | None  # newest commit both sides hold
    split_time: int | None
    own: dict[str, int]  # commits each side has that the other lacks


def shared_history(a: Side, b: Side) -> History:
    times_a, times_b = commit_times(a.root, a.ref.commit), commit_times(b.root, b.ref.commit)
    shared = times_a.keys() & times_b.keys()
    own = {a.repo: len(times_a.keys() - shared), b.repo: len(times_b.keys() - shared)}
    if not shared:
        return History(None, None, own)
    split = max(shared, key=lambda sha: times_a[sha])
    return History(split, times_a[split], own)


def suggested_keeper(a: Side, b: Side, history: History) -> str:
    """The side that carried on: more commits since the split, then the newer commit."""
    if history.own[a.repo] != history.own[b.repo]:
        return a.repo if history.own[a.repo] > history.own[b.repo] else b.repo
    return a.repo if _commit_time(a) >= _commit_time(b) else b.repo


def _commit_time(side: Side) -> int:
    out = (_git_text(side.root, "log", "-1", "--format=%ct", side.ref.commit) or "").strip()
    return int(out) if out.isdigit() else 0


# --------------------------------------------------------- the comparison


@dataclass(frozen=True)
class FileResult:
    path: str
    area: str
    state: FileState
    entry: Entry
    moved_to: str | None = None


def classify(keeper: Side, retiring: Side, ancestor: Mapping[str, str], changed: Mapping[str, Mapping[str, int]]
             ) -> list[FileResult]:
    """Sort every file of the retiring side by how it stands in the keeper.

    ``ancestor`` maps a path to its content key at the split, when it existed
    there. ``changed`` holds last-change times per side, used when a path has
    no ancestor.
    """
    by_key: dict[str, str] = {}
    for path, entry in sorted(keeper.files.items()):
        by_key.setdefault(entry.key, path)
    results = []
    for path, entry in sorted(retiring.files.items()):
        state, moved_to = _state(path, entry, keeper, by_key, ancestor, changed)
        results.append(FileResult(path, area_of(path), state, entry, moved_to))
    return results


def _state(path: str, entry: Entry, keeper: Side, by_key: Mapping[str, str], ancestor: Mapping[str, str],
           changed: Mapping[str, Mapping[str, int]]) -> tuple[FileState, str | None]:
    there = keeper.files.get(path)
    if there is not None and there.key == entry.key:
        return "same", None
    if entry.key in by_key:
        return "moved", by_key[entry.key]
    if there is None:
        return "only_in_retiring", None
    base = ancestor.get(path)
    if base is not None:
        retiring_changed, keeper_changed = entry.key != base, there.key != base
        if retiring_changed and keeper_changed:
            return "changed_in_both", None
        return ("left_behind_change", None) if retiring_changed else ("newer_in_keeper", None)
    keeper_time = changed.get("keeper", {}).get(path, 0)
    retiring_time = changed.get("retiring", {}).get(path, 0)
    return ("left_behind_change", None) if retiring_time > keeper_time else ("newer_in_keeper", None)


def ancestor_keys(retiring: Side, split: str | None, paths: set[str]) -> dict[str, str]:
    """Content keys at the split commit for ``paths`` that existed there."""
    if not split or not paths:
        return {}
    blobs = {p: b for p, b in tree_blobs(retiring.root, split).items() if p in paths}
    contents = read_blobs(retiring.root, blobs.values())
    return {path: entry_for(path, blob, contents.get(blob))[0].key for path, blob in blobs.items()}


# ----------------------------------------------------------------- notes


def similar_in(conn: sqlite3.Connection | None, retiring: str, keeper: str) -> dict[str, list[dict]]:
    """Stored overlap findings that join a retiring file to keeper files: path -> [{path, method, score}]."""
    if conn is None:
        return {}
    rows = conn.execute(
        "SELECT f.finding_id, f.method, f.score, l.repo, l.path FROM findings f "
        "JOIN finding_locations l ON l.finding_id = f.finding_id WHERE f.kind = 'overlap' AND l.repo IN (?, ?)",
        (retiring, keeper),
    ).fetchall()
    by_finding: dict[int, dict] = defaultdict(lambda: {"method": "", "score": 0.0, retiring: set(), keeper: set()})
    for finding_id, method, score, repo, path in rows:
        group = by_finding[finding_id]
        group.update(method=method, score=score)
        group[repo].add(path)
    similar: dict[str, list[dict]] = defaultdict(list)
    for group in by_finding.values():
        for path in group[retiring]:
            similar[path].extend({"path": other, "method": group["method"], "score": round(group["score"], 2)}
                                 for other in sorted(group[keeper]))
    return {path: sorted(found, key=lambda s: -s["score"])[:MAX_SIMILAR] for path, found in similar.items()}


def _term_pattern(term: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![\w-]){re.escape(term)}(?![\w-])", re.IGNORECASE)


_DATED = re.compile(r"(20\d\d-\d\d-\d\d)")


def _newest_first(path: str) -> tuple[str, str]:
    dated = _DATED.search(path)
    return (dated.group(1) if dated else "", path)


def mentions(docs: Mapping[str, str], term: str) -> list[dict]:
    """Where the keeper's own documents name an area, newest dated document first, one line each.

    A word most documents use (``email``, ``public``) says nothing about one
    area, so a term found in more than ``max(10, 5%)`` of the documents gets
    no mentions.
    """
    leaf = term.rsplit("/", 1)[-1]
    if len(leaf) < 4 or leaf.lower() in GENERIC_DIRS | BUCKET_DIRS:
        return []
    pattern = _term_pattern(leaf)
    hits: list[tuple[str, int, str]] = []
    for path, text in docs.items():
        for number, line in enumerate(text.split("\n"), start=1):
            if pattern.search(line):
                hits.append((path, number, line))
                break
    if len(hits) > max(10, len(docs) // 20):
        return []
    hits.sort(key=lambda hit: _newest_first(hit[0]), reverse=True)
    return [{"path": path, "line": number, "text": line.strip()[:200]} for path, number, line in hits[:MAX_MENTIONS]]


MAX_SAME_NAME = 3  # a file name used more often than this in the keeper (page.tsx, index.ts) points nowhere


def same_name_elsewhere(keeper: Side) -> dict[str, list[str]]:
    """Distinctive file names in the keeper and where they are."""
    by_name: dict[str, list[str]] = defaultdict(list)
    for path in sorted(keeper.files):
        by_name[PurePosixPath(path).name.lower()].append(path)
    return {name: paths for name, paths in by_name.items() if len(paths) <= MAX_SAME_NAME}


# ------------------------------------------------------------ local work


def local_work(side: Side) -> dict:
    """What this copy holds that the compared version does not: uncommitted files, and commits not pushed."""
    status = _git_text(side.root, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    paths = [p for p in wcs.parse_status(status or "") if _listed(p)]
    only_here, differs, matching, deleted = [], [], 0, 0
    for path in paths:
        full = side.root / path
        if not full.is_file():
            deleted += 1
            continue
        try:
            raw = full.read_bytes()
        except OSError:
            continue
        entry, _ = entry_for(path, git_blob_id(raw), raw)
        compared = side.files.get(path)
        if compared is None:
            only_here.append({"path": path, "lines": entry.lines})
        elif compared.key == entry.key:
            matching += 1
        else:
            differs.append({"path": path, "lines": entry.lines})
    return {
        "compared_at": side.ref.name, "commit": side.ref.commit[:12], "behind": side.ref.behind,
        "unpushed": side.ref.ahead, "only_here": only_here[:MAX_LISTED], "only_here_count": len(only_here),
        "differs": differs[:MAX_LISTED], "differs_count": len(differs), "matches_compared": matching,
        "deleted": deleted,
    }


# -------------------------------------------------------------- decisions


def pair_key(a: str, b: str) -> str:
    return "::".join(sorted((a, b)))


class DecisionStore:
    """The owner's choices per pair: the relation, the keeper and a decision per item."""

    def __init__(self, path: Path, write_json_atomic: Callable[[Path, object], None]):
        self.path = path
        self.write = write_json_atomic

    def load(self) -> dict:
        import json

        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"pairs": {}}
        return data if isinstance(data, dict) and isinstance(data.get("pairs"), dict) else {"pairs": {}}

    def pair(self, a: str, b: str) -> dict:
        return self.load()["pairs"].get(pair_key(a, b), {})

    def set_relation(self, a: str, b: str, relation: OwnerRelation | None, keeper: str | None) -> dict:
        if relation == "replaces" and keeper not in (a, b):
            raise PairError("name the project that is kept: one of the pair")
        data = self.load()
        record = data["pairs"].setdefault(pair_key(a, b), {})
        if relation is None:
            record.pop("relation", None)
            record.pop("keeper", None)
        else:
            record.update(relation=relation, keeper=keeper if relation == "replaces" else None, set_at=_now())
        self.write(self.path, data)
        return record

    def set_decision(self, a: str, b: str, item: str, decision: Decision | None, note: str = "") -> dict:
        if decision is not None and decision not in DECISIONS:
            raise PairError(f"unknown decision {decision}; use one of {', '.join(DECISIONS)}")
        data = self.load()
        items = data["pairs"].setdefault(pair_key(a, b), {}).setdefault("items", {})
        if decision is None:
            items.pop(item, None)
        else:
            items[item] = {"decision": decision, "note": note.strip()[:500], "at": _now()}
        self.write(self.path, data)
        return items.get(item, {})


def _now() -> str:
    return datetime.now(tz=timezone.utc).isoformat(timespec="seconds")


# ------------------------------------------------------------- the answers


def repo_roots(conn: sqlite3.Connection) -> dict[str, Path]:
    return {name: Path(root) for name, root in conn.execute("SELECT name, root FROM repos ORDER BY name")}


def overlap_counts(conn: sqlite3.Connection) -> dict[tuple[str, str], Counter]:
    """Overlap findings per pair of projects, by method; ``(a, a)`` counts those wholly inside ``a``.

    Folder copies are left out: they are whole copies of a project, which Stale copies answers.
    """
    repos_by_finding: dict[int, tuple[str, set[str]]] = {}
    for finding_id, method, repo in conn.execute(
            "SELECT f.finding_id, f.method, l.repo FROM findings f JOIN finding_locations l "
            "ON l.finding_id = f.finding_id WHERE f.kind = 'overlap' AND f.method != ?", (fs.FOLDER_COPY,)):
        repos_by_finding.setdefault(finding_id, (method, set()))[1].add(repo)
    counts: dict[tuple[str, str], Counter] = defaultdict(Counter)
    for method, repos in repos_by_finding.values():
        ordered = sorted(repos)
        if len(ordered) == 1:
            counts[(ordered[0], ordered[0])][method] += 1
        for i, first in enumerate(ordered):
            for second in ordered[i + 1:]:
                counts[(first, second)][method] += 1
    return counts


def list_pairs(conn: sqlite3.Connection, store: DecisionStore) -> dict:
    """Every pair of indexed projects that share history or overlap, most shared first, and apart from
    them each project or document folder with files that repeat inside it."""
    roots = repo_roots(conn)
    identities = {name: wc.git_identity(root, wc.run_git) for name, root in roots.items()}
    counts = overlap_counts(conn)
    names = sorted(roots)
    candidates = {pair for pair in counts if pair[0] != pair[1]} | {
        (a, b) for i, a in enumerate(names) for b in names[i + 1:]
        if identities[a].first_commits & identities[b].first_commits}
    saved = store.load()["pairs"]
    within = [{"project": a, "overlaps": sum(found.values()), "methods": dict(found),
               "decided": len(saved.get(pair_key(a, a), {}).get("items") or {})}
              for (a, b), found in counts.items() if a == b]
    within.sort(key=lambda w: (-w["overlaps"], w["project"]))
    pairs = []
    for a, b in candidates:
        if a not in roots or b not in roots:
            continue
        ia, ib = identities[a], identities[b]
        record = saved.get(pair_key(a, b), {})
        pairs.append({
            "a": a, "b": b, "detected": relation_from(ia.primary, ia.first_commits, ib.primary, ib.first_commits),
            "relation": record.get("relation"),
            "keeper": record.get("keeper"), "overlaps": sum(counts.get((a, b), Counter()).values()),
            "methods": dict(counts.get((a, b), Counter())), "decided": len(record.get("items") or {}),
        })
    pairs.sort(key=lambda p: (-p["overlaps"], p["a"], p["b"]))
    return {"pairs": pairs, "within": within}


def pair_detail(conn: sqlite3.Connection, store: DecisionStore, a: str, b: str) -> dict:
    """How two projects relate, and per relation what lines up, what is missing and the notes."""
    if a == b:  # a document folder is not in the index's projects, so this comes first
        return within_detail(conn, store, a)
    roots = repo_roots(conn)
    for name in (a, b):
        if name not in roots:
            raise PairError(f"{name} is not in the lookup index")
    if not (fs.is_git_folder(roots[a]) and fs.is_git_folder(roots[b])):
        return plain_pair_detail(conn, store, a, b, roots)
    side_a, side_b = read_side(a, roots[a]), read_side(b, roots[b])
    detected = detect_relation(side_a, side_b)
    record = store.pair(a, b)
    history = shared_history(side_a, side_b) if detected == "copied" else History(None, None, {})
    relation = _relation(side_a, side_b, detected, record, history)
    answer: dict = {"a": a, "b": b, "relation": relation,
                    "local": {a: local_work(side_a), b: local_work(side_b)}}
    decisions = record.get("items") or {}
    if relation["kind"] == "replaces":
        keeper, retiring = (side_a, side_b) if relation["keeper"] == a else (side_b, side_a)
        answer.update(compare_replacing(conn, keeper, retiring, history, decisions))
    elif relation["kind"] == "separate":
        answer["shared"] = shared_areas(conn, a, b, decisions)
    answer["decided"] = len(decisions)
    return answer


def within_detail(conn: sqlite3.Connection, store: DecisionStore, project: str) -> dict:
    """The files that repeat inside one project, by area, with the owner's choices."""
    decisions = store.pair(project, project).get("items") or {}
    return {"a": project, "b": project, "local": {}, "decided": len(decisions),
            "relation": {"kind": "within", "detected": "within", "set_by_owner": False,
                         "why": "Every copy listed here is inside this one project or folder"},
            "shared": within_areas(conn, project, decisions)}


def plain_pair_detail(conn: sqlite3.Connection, store: DecisionStore, a: str, b: str,
                      roots: Mapping[str, Path]) -> dict:
    """A pair with a plain folder in it: no history to compare, so the shared files only."""
    plain = [name for name in (a, b) if not fs.is_git_folder(roots[name])]
    decisions = store.pair(a, b).get("items") or {}
    return {"a": a, "b": b, "local": {}, "decided": len(decisions),
            "relation": {"kind": "separate", "detected": "separate", "set_by_owner": False, "plain": plain,
                         "why": f"{' and '.join(plain)} {'is a plain folder' if len(plain) == 1 else 'are plain folders'}"
                                ", not git projects, so there is no history to compare; these are the files they share"},
            "shared": shared_areas(conn, a, b, decisions)}


def _relation(a: Side, b: Side, detected: Relation, record: dict, history: History) -> dict:
    relation: dict = {"detected": detected, "set_by_owner": "relation" in record}
    if history.split:
        relation.update(split=_commit_summary(a, history.split), own_commits=history.own)
    if detected == "same_project" and "relation" not in record:
        relation.update(kind="same_project", why=f"Both are copies of {a.primary_remote}")
        return relation
    if record.get("relation") == "replaces":
        relation.update(kind="replaces", keeper=record["keeper"],
                        why=f"You chose {record['keeper']} as the keeper on {str(record.get('set_at', ''))[:10]}")
    elif record.get("relation") == "separate":
        relation.update(kind="separate", why="You marked them as separate projects")
    elif detected == "copied":
        keeper = suggested_keeper(a, b, history)
        relation.update(kind="replaces", keeper=keeper, why=_suggestion_why(keeper, history))
    else:
        relation.update(kind="separate",
                        why="No shared history; mark one as replacing the other to compare them file by file")
    relation["retiring"] = (b.repo if relation.get("keeper") == a.repo else a.repo) if relation["kind"] == "replaces" else None
    return relation


def _suggestion_why(keeper: str, history: History) -> str:
    other = next(name for name in history.own if name != keeper)
    return (f"Suggested: they share their first commit; since they split, {keeper} has "
            f"{history.own[keeper]} commits of its own and {other} has {history.own[other]}")


def _commit_summary(side: Side, commit: str) -> dict:
    out = (_git_text(side.root, "log", "-1", "--format=%cs%x00%s", commit) or "").strip()
    date, _, subject = out.partition("\0")
    return {"commit": commit[:12], "date": date, "subject": subject[:160]}


def compare_replacing(conn: sqlite3.Connection | None, keeper: Side, retiring: Side, history: History,
                      decisions: Mapping[str, dict]) -> dict:
    shared_paths = {p for p in retiring.files if p in keeper.files and keeper.files[p].key != retiring.files[p].key}
    ancestor = ancestor_keys(retiring, history.split, shared_paths)
    undated = shared_paths - ancestor.keys()
    changed = {"keeper": last_changes(keeper.root, keeper.ref.commit, undated),
               "retiring": last_changes(retiring.root, retiring.ref.commit, undated)}
    results = classify(keeper, retiring, ancestor, changed)
    return {
        "keeper": keeper.repo, "retiring": retiring.repo,
        "lines_up": _lines_up(results),
        "gaps": _gap_areas(conn, keeper, retiring, results, decisions),
        "changes_left_behind": _left_behind(results, decisions),
        "only_in_keeper": sum(1 for p in keeper.files if p not in retiring.files),
    }


def _lines_up(results: Sequence[FileResult]) -> dict:
    counted = Counter(r.state for r in results if r.state in LINES_UP)
    by_area = Counter(r.area for r in results if r.state in LINES_UP)
    return {"files": sum(counted.values()), "by_state": dict(counted),
            "areas": [{"area": area, "files": n} for area, n in by_area.most_common()]}


def _gap_areas(conn: sqlite3.Connection | None, keeper: Side, retiring: Side, results: Sequence[FileResult],
               decisions: Mapping[str, dict]) -> list[dict]:
    present = Counter(r.area for r in results if r.state != "only_in_retiring")
    missing: dict[str, list[FileResult]] = defaultdict(list)
    for result in results:
        if result.state == "only_in_retiring":
            missing[result.area].append(result)
    similar = similar_in(conn, retiring.repo, keeper.repo)
    names = same_name_elsewhere(keeper)
    areas = []
    for area, files in missing.items():
        category = Counter(f.entry.category for f in files).most_common(1)[0][0]
        areas.append({
            "area": area,
            "role": role_of(area, category),
            "kind": "missing" if not present[area] else "partly",
            "category": category,
            "files_count": len(files),
            "lines": sum(f.entry.lines or 0 for f in files),
            "in_keeper": present[area],
            "files": [_gap_file(f, similar, names) for f in files[:MAX_LISTED]],
            "mentions": mentions(keeper.docs, area),
            "decision": decisions.get(f"area:{area}"),
        })
    areas.sort(key=lambda g: (_ROLE_ORDER[g["role"]], g["category"] != "code", -g["lines"], g["area"]))
    return areas


def _gap_file(result: FileResult, similar: Mapping[str, list[dict]], names: Mapping[str, list[str]]) -> dict:
    name = PurePosixPath(result.path).name
    return {
        "path": result.path, "lines": result.entry.lines, "category": result.entry.category,
        "same_name_in_keeper": names.get(name.lower(), [])[:MAX_SIMILAR],
        "similar_in_keeper": similar.get(result.path, []),
    }


def _left_behind(results: Sequence[FileResult], decisions: Mapping[str, dict]) -> list[dict]:
    found = [r for r in results if r.state in ("left_behind_change", "changed_in_both")]
    found.sort(key=lambda r: (r.state != "left_behind_change", _ROLE_ORDER[role_of(r.area, r.entry.category)],
                              r.entry.category != "code", r.area, r.path))
    return [{"path": r.path, "area": r.area, "role": role_of(r.area, r.entry.category), "state": r.state,
             "lines": r.entry.lines,
             "category": r.entry.category, "decision": decisions.get(f"file:{r.path}")} for r in found[:MAX_LISTED]]


def shared_areas(conn: sqlite3.Connection, a: str, b: str, decisions: Mapping[str, dict]) -> list[dict]:
    """The stored overlap findings between two separate projects, grouped by the area on ``a``'s side."""
    rows = conn.execute(
        "SELECT f.finding_id, f.fingerprint, f.method, f.score, l.repo, l.path, l.start_line FROM findings f "
        "JOIN finding_locations l ON l.finding_id = f.finding_id WHERE f.kind = 'overlap' AND f.finding_id IN "
        "(SELECT finding_id FROM finding_locations WHERE repo = ? INTERSECT "
        " SELECT finding_id FROM finding_locations WHERE repo = ?)", (a, b)).fetchall()
    items: dict[int, dict] = {}
    for finding_id, fingerprint, method, score, repo, path, line in rows:
        item = items.setdefault(finding_id, {"fingerprint": fingerprint, "method": method,
                                             "score": round(score, 2), a: [], b: [], "others": []})
        (item[repo] if repo in (a, b) else item["others"]).append({"repo": repo, "path": path, "line": line})
    return _by_area(items.values(), a, decisions)


def _by_area(items: Iterable[dict], side: str, decisions: Mapping[str, dict]) -> list[dict]:
    """Findings grouped by the area of their first copy in ``side``, largest group first, with the choices."""
    by_area: dict[str, list[dict]] = defaultdict(list)
    for item in items:
        first = item[side][0]["path"] if item[side] else ""
        document = item["method"] in (fs.DOCUMENT_COPY, fs.DOCUMENT_NEAR)
        by_area[document_area(first) if document else area_of(first)].append(item)
    areas = [{"area": area, "count": len(found), "methods": dict(Counter(i["method"] for i in found)),
              "items": sorted(found, key=lambda i: -i["score"])[:MAX_LISTED],
              "decision": decisions.get(f"area:{area}")} for area, found in by_area.items()]
    areas.sort(key=lambda g: (-g["count"], g["area"]))
    return areas


def within_areas(conn: sqlite3.Connection, project: str, decisions: Mapping[str, dict]) -> list[dict]:
    """The stored overlap findings whose every copy is inside ``project``, grouped by the first copy's area."""
    rows = conn.execute(
        "SELECT f.finding_id, f.fingerprint, f.method, f.score, l.path, l.start_line FROM findings f "
        "JOIN finding_locations l ON l.finding_id = f.finding_id WHERE f.kind = 'overlap' AND f.method != ? "
        "AND f.finding_id IN (SELECT finding_id FROM finding_locations GROUP BY finding_id "
        "HAVING MIN(repo) = ? AND MAX(repo) = ?) ORDER BY f.finding_id, l.path",
        (fs.FOLDER_COPY, project, project)).fetchall()
    items: dict[int, dict] = {}
    for finding_id, fingerprint, method, score, path, line in rows:
        item = items.setdefault(finding_id, {"fingerprint": fingerprint, "method": method,
                                             "score": round(score, 2), project: [], "others": []})
        item[project].append({"repo": project, "path": path, "line": line})
    return _by_area(items.values(), project, decisions)
