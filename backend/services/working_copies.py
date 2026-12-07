"""Copies of a project across the owner's folders (Chunk 11, slice 11a).

A copy scan (the "tune-up") walks the roots the owner listed in
``working-copy-roots.json`` beside the lookup index, finds project folders,
and groups the folders that are copies of one project, even when their names
differ. Each group becomes a ``folder_copy`` overlap finding.

Roots have a mode:

- ``full`` (local code folders): files are listed, read-only git commands
  run in git folders, and a few files are hashed to confirm a match.
- ``metadata`` (OneDrive and business folders): names, sizes, modified times
  and attributes are listed, and nothing else. No file is opened, hashed or
  executed, and no git command runs, because even ``git status`` can rewrite
  the index.

In either mode a file Windows marks as cloud-only or recall-on-access is
never opened (opening it would download it), a full root never enters a
synced folder (a reparse-point directory), and secret-looking files are
skipped by name. Nothing is written inside any scanned folder: the listing
goes to ``working-copies.sqlite3`` beside the index, and the findings to
the index.

A folder is a project when it holds ``.git`` (the walk stops there) or a
build marker such as ``package.json``. Notes files such as ``START_HERE.md``
are not markers: business folders use them too. A marker folder that holds a git
repository is a container, not a project, and the top-most marker folder
wins otherwise. Copies are grouped by git identity (the same remote, or the
same first commit when one side has no remote; ``origin`` is the remote that
counts when there are several), then by their files:
relative path plus size, with contents hashed only in full roots. Two
folders with different remotes, or different first commits, are never
grouped: they are separate projects that share a template.
"""

from __future__ import annotations

import functools
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import time
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path, PurePosixPath
from typing import Literal, Protocol
from urllib.request import pathname2url

from . import findings as fs

Mode = Literal["full", "metadata"]

METHOD = fs.FOLDER_COPY
ACTION = ("Pick the current copy, fold in any work only the others have, then archive the rest. "
          "The scan only reports; moving, merging and deleting stay with you.")
GIT_TIMEOUT_S = 30
MAX_HASH_BYTES = 5_000_000
HASH_SAMPLE = 12  # shared files hashed to confirm a match between two full-root folders
MIN_SHARED = 5  # shared files (path and size) before two folders can be copies
COPY_SHARE = 0.5  # shared share of the smaller folder's files
NAMED_COPY_SHARE = 0.3  # the lower bar when the folder names also match
BOILERPLATE_FOLDERS = 8  # a path and size found in more folders than this is ignored

# Windows file attributes (os.stat_result.st_file_attributes). Other systems' markers are mapped onto these
# bits by stat_attrs, so every rule below reads one set of attributes.
_HIDDEN, _SYSTEM, _OFFLINE, _REPARSE = 0x2, 0x4, 0x1000, 0x400
_RECALL_ON_OPEN, _RECALL_ON_DATA_ACCESS = 0x40000, 0x400000
CLOUD_ONLY = _OFFLINE | _RECALL_ON_OPEN | _RECALL_ON_DATA_ACCESS
_DIRECTORY = 0x10  # FILE_ATTRIBUTE_DIRECTORY; snapshots set it on every system
SYNC_TOLERANCE = 50  # entries a sync may change in one root during a verified scan
# macOS file flags (os.stat_result.st_flags): hidden in Finder, and a dataless file-provider placeholder
# (OneDrive, iCloud) whose contents download when it is opened.
_UF_HIDDEN, _SF_DATALESS = 0x8000, 0x40000000
# Network and user-space file systems: on Linux, OneDrive and similar are FUSE mounts (rclone, onedriver), and
# opening a file there fetches it. A full root does not enter their mount points.
_REMOTE_FS = ("fuse", "nfs", "cifs", "smb", "sshfs", "davfs", "9p", "afs", "ceph", "glusterfs")
# macOS folders that hold file-provider and iCloud content; a full root does not enter them.
_MAC_SYNC_DIRS = ("library/cloudstorage", "library/mobile documents")

MARKER_FILES = frozenset({
    "package.json", "pyproject.toml", "setup.py", "setup.cfg", "requirements.txt", "cargo.toml", "go.mod",
    "pom.xml", "build.gradle", "build.gradle.kts", "composer.json", "gemfile", "pubspec.yaml", "deno.json",
    "manage.py", "graphify-out",
})
MARKER_SUFFIXES = (".sln", ".csproj", ".xcodeproj")
SKIP_DIRS = fs.SKIP_DIRS | {"site-packages", "target", ".tox", ".mypy_cache", ".pytest_cache"}
_LABEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._-]{1,39}$")


# -------------------------------------------------------------------- roots


@dataclass(frozen=True)
class Root:
    label: str  # the first part of every handle in this root, e.g. "profile:Code/app"
    path: Path
    mode: Mode
    exclude: frozenset[str] = frozenset()  # folder paths relative to the root, lower case, "/" separated


def roots_path(index_file: Path) -> Path:
    return index_file.with_name("working-copy-roots.json")


def inventory_path(index_file: Path) -> Path:
    return index_file.with_name("working-copies.sqlite3")


def load_roots(path: Path) -> list[Root]:
    """The roots file: ``{"roots": [{"label", "path", "mode", "exclude": [...]}]}``. Errors name the problem."""
    if not path.is_file():
        raise ValueError(f"no roots file; write {path.name} beside the lookup index (see docs)")
    data = json.loads(path.read_text(encoding="utf-8"))
    entries = data.get("roots") if isinstance(data, dict) else None
    if not isinstance(entries, list) or not entries:
        raise ValueError(f"{path.name}: expected {{\"roots\": [...]}} with at least one root")
    roots = [_root(entry, index) for index, entry in enumerate(entries)]
    labels = [root.label for root in roots]
    if len(set(labels)) != len(labels):
        raise ValueError(f"{path.name}: root labels must be unique")
    return roots


def _root(entry: object, index: int) -> Root:
    if not isinstance(entry, dict):
        raise ValueError(f"root {index}: expected an object")
    label, raw_path, mode = entry.get("label"), entry.get("path"), entry.get("mode")
    if not isinstance(label, str) or not _LABEL.match(label):
        raise ValueError(f"root {index}: label must be 2-40 letters, digits, spaces, dots, dashes or underscores")
    if mode not in ("full", "metadata"):
        raise ValueError(f"root {label}: mode must be 'full' or 'metadata'")
    if not isinstance(raw_path, str) or not Path(raw_path).is_absolute():
        raise ValueError(f"root {label}: path must be absolute")
    exclude = entry.get("exclude", [])
    if not isinstance(exclude, list) or not all(isinstance(item, str) for item in exclude):
        raise ValueError(f"root {label}: exclude must be a list of folder paths relative to the root")
    return Root(label, Path(raw_path), mode, frozenset(_rel_key(item) for item in exclude))


def _rel_key(rel: str) -> str:
    return rel.replace("\\", "/").strip("/").lower()


# --------------------------------------------------------------- the walk


@dataclass(frozen=True)
class FileInfo:
    size: int
    mtime_ns: int
    attrs: int

    @property
    def cloud_only(self) -> bool:
        return bool(self.attrs & CLOUD_ONLY)


@dataclass
class WalkCounts:
    folders: int = 0
    unreadable: int = 0
    synced_skipped: int = 0  # reparse-point folders a full root does not enter
    cloud_only_files: int = 0
    secret_names_skipped: int = 0


def stat_attrs(stat: os.stat_result) -> int:
    """Windows-style attribute bits on any system: macOS's hidden flag counts as hidden, and a dataless
    placeholder as offline (cloud-only)."""
    attrs = int(getattr(stat, "st_file_attributes", 0))
    flags = int(getattr(stat, "st_flags", 0))
    if flags & _UF_HIDDEN:
        attrs |= _HIDDEN
    if flags & _SF_DATALESS:
        attrs |= _OFFLINE
    return attrs


@functools.lru_cache(maxsize=1)
def remote_mounts() -> frozenset[str]:
    """Mount points of network and FUSE file systems (Linux; empty elsewhere). Read once per process."""
    try:
        text = Path("/proc/self/mountinfo").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return frozenset()
    return parse_mountinfo(text)


def parse_mountinfo(text: str) -> frozenset[str]:
    found: set[str] = set()
    for line in text.splitlines():
        fields, separator, rest = line.partition(" - ")
        parts = fields.split()
        if separator and len(parts) > 4 and rest.split()[:1] and rest.split()[0].startswith(_REMOTE_FS):
            # mountinfo escapes spaces and other characters as \ooo octal
            found.add(os.path.normpath(re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), parts[4])))
    return frozenset(found)


def _attrs(entry: os.DirEntry) -> int:
    # On Windows the directory listing already carries the attributes, and elsewhere this is lstat: it opens nothing.
    attrs = stat_attrs(entry.stat(follow_symlinks=False))
    if entry.is_dir(follow_symlinks=False) and os.path.normpath(entry.path) in remote_mounts():
        attrs |= _REPARSE  # treated like a Windows sync root
    return attrs


def _synced_dir(rel: str, attrs: int) -> bool:
    """A folder a full root must not enter: a sync root, a cloud-only folder, or macOS file-provider storage."""
    return bool(attrs & (_REPARSE | CLOUD_ONLY)) or _rel_key(rel).endswith(_MAC_SYNC_DIRS)


def _link(entry: os.DirEntry) -> bool:
    return entry.is_symlink() or entry.is_junction()


def _scandir(path: Path, counts: WalkCounts) -> list[os.DirEntry]:
    try:
        with os.scandir(path) as listing:
            return list(listing)
    except OSError:
        counts.unreadable += 1
        return []


@dataclass(frozen=True)
class Candidate:
    rel: str  # "/" separated, "" for the root itself
    kind: Literal["git", "project"]


def discover(root: Root, other_roots: Iterable[Path], counts: WalkCounts) -> list[Candidate]:
    """Project folders under a root: git folders (the walk stops there) and top-most marker folders."""
    others = {os.path.normcase(str(path)) for path in other_roots}
    found: list[Candidate] = []
    stack: list[tuple[Path, str]] = [(root.path, "")]
    while stack:
        path, rel = stack.pop()
        counts.folders += 1
        entries = _scandir(path, counts)
        names = {entry.name.lower() for entry in entries}
        if ".git" in names:
            found.append(Candidate(rel, "git"))
            continue
        if names & MARKER_FILES or any(name.endswith(MARKER_SUFFIXES) for name in names):
            found.append(Candidate(rel, "project"))
        for entry in entries:
            child = f"{rel}/{entry.name}" if rel else entry.name
            if entry.is_dir(follow_symlinks=False) and _enter(root, entry, child, others, counts):
                stack.append((Path(entry.path), child))
    return _projects(found)


def _enter(root: Root, entry: os.DirEntry, rel: str, others: set[str], counts: WalkCounts) -> bool:
    name = entry.name.lower()
    if name in SKIP_DIRS or name.startswith(".") or _link(entry) or _rel_key(rel) in root.exclude:
        return False
    attrs = _attrs(entry)
    if attrs & (_HIDDEN | _SYSTEM) or os.path.normcase(entry.path) in others:
        return False
    if root.mode == "full" and _synced_dir(rel, attrs):
        counts.synced_skipped += 1
        return False
    return True


def _projects(found: Sequence[Candidate]) -> list[Candidate]:
    """Drop marker folders that hold a git folder (containers), then keep only the top-most marker folders."""
    gits = [c.rel for c in found if c.kind == "git"]
    markers = [c.rel for c in found if c.kind == "project" and not any(_inside(git, c.rel) for git in gits)]
    top = [rel for rel in markers if not any(other != rel and _inside(rel, other) for other in markers)]
    return sorted([c for c in found if c.kind == "git"] + [Candidate(rel, "project") for rel in top],
                  key=lambda c: c.rel)


def _inside(rel: str, ancestor: str) -> bool:
    return ancestor == "" or rel.lower().startswith(ancestor.lower() + "/")


def list_files(folder: Path, mode: Mode, counts: WalkCounts, keep: Callable[[str], bool] | None = None,
               ) -> dict[str, FileInfo]:
    """Every file under a project folder by relative path: names, sizes, times and attributes only."""
    files: dict[str, FileInfo] = {}
    stack: list[tuple[Path, str]] = [(folder, "")]
    while stack:
        path, rel = stack.pop()
        for entry in _scandir(path, counts):
            child = f"{rel}/{entry.name}" if rel else entry.name
            if _link(entry) or entry.name.lower() == ".git":  # a worktree's .git is a pointer file, not content
                continue
            if entry.is_dir(follow_symlinks=False):
                if _enter_project_dir(entry, mode):
                    stack.append((Path(entry.path), child))
                continue
            if fs._SECRET_NAME.search(entry.name):
                counts.secret_names_skipped += 1
                continue
            if keep is not None and not keep(child):
                continue
            stat = entry.stat(follow_symlinks=False)
            info = FileInfo(int(stat.st_size), int(stat.st_mtime_ns), stat_attrs(stat))
            counts.cloud_only_files += info.cloud_only
            files[child] = info
    return files


def _enter_project_dir(entry: os.DirEntry, mode: Mode) -> bool:
    if entry.name.lower() in SKIP_DIRS:
        return False
    return not (mode == "full" and _attrs(entry) & (_REPARSE | CLOUD_ONLY))


# -------------------------------------------------------------------- git


@dataclass(frozen=True)
class GitIdentity:
    remotes: frozenset[str] = frozenset()  # every remote, normalised
    primary: str | None = None  # origin, or the only remote: what copies are matched on
    first_commits: frozenset[str] = frozenset()
    worktree: bool = False  # .git is a file: a linked worktree or a submodule
    readable: bool = False


class GitRunner(Protocol):
    def __call__(self, folder: Path, args: Sequence[str], stdin: str | None = None) -> str | None: ...


def run_git(folder: Path, args: Sequence[str], stdin: str | None = None) -> str | None:
    """A read-only git command in a full-root folder: optional locks and the file-system monitor off.

    Exit status 1 is an answer, not a failure: ``config``, ``symbolic-ref`` and ``check-ignore`` use it
    for "nothing matched". None means git could not answer (status 128, a timeout, or no git).
    """
    env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0"}
    try:
        done = subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false", "--no-optional-locks",
             "-C", str(folder), *args],
            input=None if stdin is None else stdin.encode("utf-8"), capture_output=True, timeout=GIT_TIMEOUT_S,
            env=env)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.decode("utf-8", "replace") if done.returncode in (0, 1) else None


def normalise_remote(url: str) -> str:
    """host/owner/repo, with any user name, password or token dropped."""
    text = url.strip()
    scp = re.match(r"^[\w.-]+@([\w.-]+):(.+)$", text)
    if scp:
        host, rest = scp.groups()
    else:
        text = re.sub(r"^[a-z][a-z0-9+.-]*://", "", text, flags=re.IGNORECASE)
        host, _, rest = text.rpartition("@")[2].partition("/")
    rest = rest.strip("/").removesuffix(".git")
    return (f"{host}/{rest}" if rest else host).lower()


def git_identity(folder: Path, git: GitRunner) -> GitIdentity:
    remotes_text = git(folder, ["config", "--get-regexp", r"^remote\..*\.url$"])
    firsts = git(folder, ["rev-list", "--max-parents=0", "HEAD"])
    named = {key.removeprefix("remote.").removesuffix(".url"): normalise_remote(url)
             for key, _, url in (line.partition(" ") for line in (remotes_text or "").splitlines()) if url}
    # A second remote (an upstream template, another project) would join unrelated folders, so only one counts.
    primary = named.get("origin") or (next(iter(named.values())) if len(set(named.values())) == 1 else None)
    return GitIdentity(remotes=frozenset(named.values()), primary=primary, first_commits=frozenset((firsts or "").split()),
                       worktree=(folder / ".git").is_file(), readable=firsts is not None)


def git_files(folder: Path, git: GitRunner) -> frozenset[str] | None:
    """Tracked and untracked-but-not-ignored paths, or None when git cannot list them."""
    out = git(folder, ["ls-files", "-z", "--cached", "--others", "--exclude-standard"])
    return None if out is None else frozenset(part for part in out.split("\0") if part)


# ---------------------------------------------------------------- folders


@dataclass
class Folder:
    root: Root
    rel: str
    kind: Literal["git", "project"]
    files: dict[str, FileInfo]
    identity: GitIdentity = field(default_factory=GitIdentity)

    @property
    def handle(self) -> str:
        return f"{self.root.label}:{self.rel}"

    @property
    def path(self) -> Path:
        return self.root.path / self.rel if self.rel else self.root.path

    @property
    def name(self) -> str:
        return PurePosixPath(self.rel).name or self.root.label

    @property
    def newest_mtime_ns(self) -> int:
        return max((info.mtime_ns for info in self.files.values()), default=0)


def read_folder(root: Root, candidate: Candidate, git: GitRunner, counts: WalkCounts) -> Folder:
    path = root.path / candidate.rel if candidate.rel else root.path
    identity, keep = GitIdentity(), None
    if candidate.kind == "git" and root.mode == "full":
        identity = git_identity(path, git)
        tracked = git_files(path, git)
        if tracked is not None:
            keep = tracked.__contains__
    return Folder(root, candidate.rel, candidate.kind, list_files(path, root.mode, counts, keep), identity)


# --------------------------------------------------------------- grouping


@dataclass(frozen=True)
class Link:
    a: int
    b: int
    how: str  # "git remote", "first commit" or "files"
    score: float
    note: str = ""


def _key(path: str, info: FileInfo) -> str:
    return f"{path.lower()}\0{info.size}"


def _name_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", re.sub(r"\b(copy|old|backup|bak|archive)\b", "", name.lower()))


def similar_names(a: str, b: str) -> bool:
    ka, kb = _name_key(a), _name_key(b)
    return min(len(ka), len(kb)) >= 4 and (ka in kb or kb in ka)


def git_links(folders: Sequence[Folder]) -> list[Link]:
    """Folders that share a main remote, or a first commit (joined only when their main remotes agree)."""
    links: list[Link] = []
    by_token: dict[tuple[str, str], list[int]] = defaultdict(list)
    for index, folder in enumerate(folders):
        if folder.identity.primary:
            by_token[("git remote", folder.identity.primary)].append(index)
        for commit in folder.identity.first_commits:
            by_token[("first commit", commit)].append(index)
    for (how, _), members in sorted(by_token.items(), key=lambda item: (item[0][0] != "git remote", item[0])):
        links += [Link(members[0], other, how, 1.0) for other in members[1:]]
    return links


def file_links(folders: Sequence[Folder]) -> list[Link]:
    """Pairs whose files match by relative path and size, as a share of the smaller folder's files."""
    keys = [{_key(path, info) for path, info in folder.files.items()} for folder in folders]
    shared, common = _shared_counts(keys)
    links: list[Link] = []
    for (a, b), count in shared.items():
        smaller = min(len(keys[a] - common), len(keys[b] - common))
        share = count / smaller if smaller else 0.0
        bar = NAMED_COPY_SHARE if similar_names(folders[a].name, folders[b].name) else COPY_SHARE
        if count >= MIN_SHARED and share >= bar:
            links.append(Link(a, b, "files", round(min(share, 1.0), 3)))
    return sorted(links, key=lambda link: -link.score)


def _shared_counts(keys: Sequence[set[str]]) -> tuple[dict[tuple[int, int], int], set[str]]:
    """How many keys each pair of folders shares, and the boilerplate keys (in too many folders) left out."""
    holders: dict[str, list[int]] = defaultdict(list)
    for index, folder_keys in enumerate(keys):
        for key in folder_keys:
            holders[key].append(index)
    common = {key for key, members in holders.items() if len(members) > BOILERPLATE_FOLDERS}
    shared: dict[tuple[int, int], int] = defaultdict(int)
    for key, members in holders.items():
        if key not in common:
            for a, b in combinations(members, 2):
                shared[(a, b)] += 1
    return shared, common


class _Groups:
    """Union-find that never joins two folders with different main remotes or different first commits."""

    def __init__(self, folders: Sequence[Folder]) -> None:
        self.parent = list(range(len(folders)))
        self.remotes = [{f.identity.primary} if f.identity.primary else set() for f in folders]
        self.firsts = [set(f.identity.first_commits) for f in folders]

    def find(self, index: int) -> int:
        while self.parent[index] != index:
            self.parent[index] = self.parent[self.parent[index]]
            index = self.parent[index]
        return index

    def join(self, a: int, b: int) -> bool:
        ra, rb = self.find(a), self.find(b)
        if ra == rb or _conflict(self.remotes[ra], self.remotes[rb]) or _conflict(self.firsts[ra], self.firsts[rb]):
            return False
        self.parent[rb] = ra
        self.remotes[ra] |= self.remotes[rb]
        self.firsts[ra] |= self.firsts[rb]
        return True


def _conflict(a: set[str], b: set[str]) -> bool:
    return bool(a and b and not a & b)


def confirm(folders: Sequence[Folder], link: Link, hasher: Callable[[Path], str | None]) -> Link | None:
    """Hash a sample of the shared files when both folders are in full roots. None when contents disagree."""
    a, b = folders[link.a], folders[link.b]
    if a.root.mode != "full" or b.root.mode != "full":
        return Link(link.a, link.b, link.how, link.score, "names and sizes only")
    shared = _hashable_shared(a, b)
    sample = shared[:: max(1, len(shared) // HASH_SAMPLE)][:HASH_SAMPLE]
    pairs = [(hasher(a.path / path), hasher(b.path / path)) for path in sample]
    compared = [(x, y) for x, y in pairs if x and y]
    if len(compared) < 3:
        return Link(link.a, link.b, link.how, link.score, "names and sizes only")
    same = sum(1 for x, y in compared if x == y)
    if same / len(compared) < 0.5:
        return None
    return Link(link.a, link.b, link.how, link.score, f"contents confirmed {same}/{len(compared)}")


def _hashable_shared(a: Folder, b: Folder) -> list[str]:
    """Paths in both folders with the same non-zero size, both local (not cloud-only) and small enough to hash."""
    def hashable(info: FileInfo | None) -> bool:
        return info is not None and 0 < info.size <= MAX_HASH_BYTES and not info.cloud_only

    return sorted(path for path, info in a.files.items()
                  if hashable(info) and hashable(other := b.files.get(path)) and other.size == info.size)


def hash_file(path: Path) -> str | None:
    """SHA-256 of a full-root file the caller has already checked is local (not cloud-only)."""
    try:
        if path.stat().st_size > MAX_HASH_BYTES:
            return None
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1 << 20), b""):
                digest.update(block)
        return digest.hexdigest()
    except OSError:
        return None


@dataclass(frozen=True)
class CopyGroup:
    members: tuple[int, ...]  # newest change first
    links: tuple[Link, ...]


def group_copies(folders: Sequence[Folder], hasher: Callable[[Path], str | None] = hash_file) -> list[CopyGroup]:
    groups = _Groups(folders)
    kept: list[Link] = [link for link in git_links(folders) if groups.join(link.a, link.b)]
    for link in file_links(folders):
        if groups.find(link.a) == groups.find(link.b):
            continue
        checked = confirm(folders, link, hasher)
        if checked is not None and groups.join(checked.a, checked.b):
            kept.append(checked)
    members: dict[int, list[int]] = defaultdict(list)
    for index in range(len(folders)):
        members[groups.find(index)].append(index)
    result = []
    for group in members.values():
        if len(group) > 1:
            ordered = tuple(sorted(group, key=lambda i: (-folders[i].newest_mtime_ns, folders[i].handle)))
            result.append(CopyGroup(ordered, tuple(link for link in kept if groups.find(link.a) == groups.find(group[0]))))
    return sorted(result, key=lambda g: folders[g.members[0]].handle)


def copy_finding(folders: Sequence[Folder], group: CopyGroup) -> fs.Finding:
    handles = [folders[i].handle for i in group.members]
    hows = sorted({link.how for link in group.links})
    file_scores = [link for link in group.links if link.how == "files"]
    score = min((link.score for link in file_scores), default=1.0)
    notes = sorted({link.note for link in file_scores if link.note})
    detail = f"{len(handles)} copies of one project, matched by {', '.join(hows)}"
    if file_scores:
        detail += f" (files: {round(score * 100)}% of the smaller copy's, {'; '.join(notes)})"
    worktrees = sum(1 for i in group.members if folders[i].identity.worktree)
    if worktrees:
        detail += f"; {worktrees} linked worktree{'s' if worktrees > 1 else ''}"
    locations = tuple(fs.Location(folders[i].root.label, folders[i].rel) for i in group.members)
    return fs.Finding("overlap", METHOD, fs.fingerprint(METHOD, *sorted(handles)), locations, score, ACTION,
                      detail + "; newest change first")


# -------------------------------------------------------------------- scan


@dataclass(frozen=True)
class CopyScan:
    folders: tuple[Folder, ...]
    groups: tuple[CopyGroup, ...]
    counts: WalkCounts
    seconds: dict[str, float]
    scanned_at: str

    def findings(self) -> list[fs.Finding]:
        return [copy_finding(self.folders, group) for group in self.groups]


def scan(roots: Sequence[Root], git: GitRunner = run_git,
         hasher: Callable[[Path], str | None] = hash_file) -> CopyScan:
    counts = WalkCounts()
    seconds: dict[str, float] = {}
    started = time.perf_counter()
    candidates = [(root, c) for root in roots
                  for c in discover(root, [other.path for other in roots if other is not root], counts)]
    seconds["discover"] = time.perf_counter() - started
    mark = time.perf_counter()
    folders = tuple(read_folder(root, candidate, git, counts) for root, candidate in candidates)
    seconds["list"] = time.perf_counter() - mark
    mark = time.perf_counter()
    groups = tuple(group_copies(folders, hasher))
    seconds["group"] = time.perf_counter() - mark
    return CopyScan(folders, groups, counts, {k: round(v, 2) for k, v in seconds.items()},
                    datetime.now(tz=timezone.utc).isoformat(timespec="seconds"))


# ------------------------------------------------------------------ storage


INVENTORY_SCHEMA = """
CREATE TABLE IF NOT EXISTS folders (
    folder_id INTEGER PRIMARY KEY,
    root TEXT NOT NULL,
    rel TEXT NOT NULL,
    mode TEXT NOT NULL,
    kind TEXT NOT NULL,
    remotes TEXT NOT NULL,
    primary_remote TEXT,
    first_commits TEXT NOT NULL,
    worktree INTEGER NOT NULL,
    file_count INTEGER NOT NULL,
    total_bytes INTEGER NOT NULL,
    newest_mtime_ns INTEGER NOT NULL,
    UNIQUE (root, rel)
);
CREATE TABLE IF NOT EXISTS files (
    folder_id INTEGER NOT NULL REFERENCES folders(folder_id) ON DELETE CASCADE,
    path TEXT NOT NULL,
    size INTEGER NOT NULL,
    mtime_ns INTEGER NOT NULL,
    attrs INTEGER NOT NULL,
    PRIMARY KEY (folder_id, path)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS scan_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def connect_inventory(path: Path, *, read_only: bool = False) -> sqlite3.Connection:
    from .lookup_index import SyncedLocationError, synced_root

    synced = synced_root(path)
    if synced:
        raise SyncedLocationError(f"the copy inventory must not live in a synced folder ({synced}): {path}")
    if read_only:
        return sqlite3.connect(f"file:{pathname2url(str(path.resolve()))}?mode=ro", uri=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, isolation_level=None)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(INVENTORY_SCHEMA)
    return conn


def backup_inventory(source: Path, destination: Path) -> None:
    """Take a consistent SQLite snapshot, including cached edits, even with active cockpit readers."""
    with closing(connect_inventory(source, read_only=True)) as src, closing(connect_inventory(destination)) as dest:
        src.backup(dest)


def write_inventory(conn: sqlite3.Connection, result: CopyScan) -> None:
    """Replace the stored listing with this scan's, in one transaction."""
    meta = {"scanned_at": result.scanned_at, "folders": str(len(result.folders)),
            "groups": str(len(result.groups)), "seconds": json.dumps(result.seconds)}
    conn.execute("BEGIN IMMEDIATE")
    try:
        for table in ("files", "folders", "scan_meta"):
            conn.execute(f"DELETE FROM {table}")
        for folder in result.folders:
            _insert_folder(conn, folder)
        conn.executemany("INSERT INTO scan_meta(key, value) VALUES (?, ?)", sorted(meta.items()))
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def _insert_folder(conn: sqlite3.Connection, folder: Folder) -> None:
    folder_id = conn.execute(
        "INSERT INTO folders(root, rel, mode, kind, remotes, primary_remote, first_commits, worktree, file_count, "
        "total_bytes, newest_mtime_ns) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING folder_id",
        (folder.root.label, folder.rel, folder.root.mode, folder.kind,
         json.dumps(sorted(folder.identity.remotes)), folder.identity.primary, json.dumps(sorted(folder.identity.first_commits)),
         int(folder.identity.worktree), len(folder.files), sum(info.size for info in folder.files.values()),
         folder.newest_mtime_ns),
    ).fetchone()[0]
    conn.executemany("INSERT INTO files(folder_id, path, size, mtime_ns, attrs) VALUES (?, ?, ?, ?, ?)",
                     [(folder_id, path, info.size, info.mtime_ns, info.attrs) for path, info in folder.files.items()])


def write_copy_findings(conn: sqlite3.Connection, found: Sequence[fs.Finding]) -> None:
    """Replace the ``folder_copy`` findings in the index, leaving the file scan's findings alone."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute("DELETE FROM finding_locations WHERE finding_id IN "
                     "(SELECT finding_id FROM findings WHERE method = ?)", (METHOD,))
        conn.execute("DELETE FROM findings WHERE method = ?", (METHOD,))
        for finding in found:
            fs._insert_finding(conn, finding)
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


# ------------------------------------------------------------- validation


Snapshot = dict[str, tuple[int, int, int]]  # relative path -> size, modified time, attributes


def metadata_snapshot(root: Path) -> Snapshot:
    """Names, sizes, modified times and attributes of everything under a root, opening no file."""
    counts = WalkCounts()
    snap: Snapshot = {}
    stack: list[tuple[Path, str]] = [(root, "")]
    while stack:
        path, rel = stack.pop()
        for entry in _scandir(path, counts):
            child = f"{rel}/{entry.name}" if rel else entry.name
            stat = entry.stat(follow_symlinks=False)
            folder = entry.is_dir(follow_symlinks=False)
            snap[child] = (int(stat.st_size), int(stat.st_mtime_ns), stat_attrs(stat) | (_DIRECTORY if folder else 0))
            if folder and not _link(entry):
                stack.append((Path(entry.path), child))
    return snap


@dataclass(frozen=True)
class SnapshotDiff:
    added: int
    removed: int
    modified: int
    downloaded: int  # files cloud-only before and held locally after: what opening a placeholder does

    @property
    def total(self) -> int:
        return self.added + self.removed + self.modified


def compare_snapshots(before: Snapshot, after: Snapshot) -> SnapshotDiff:
    modified = [key for key in before.keys() & after.keys() if before[key] != after[key]]
    downloaded = sum(1 for key in modified if not before[key][2] & _DIRECTORY
                     and before[key][2] & CLOUD_ONLY and not after[key][2] & CLOUD_ONLY)
    return SnapshotDiff(len(after.keys() - before.keys()), len(before.keys() - after.keys()), len(modified), downloaded)


def snapshot_changes(before: Snapshot, after: Snapshot) -> int:
    return compare_snapshots(before, after).total


def protected_output_root(metadata: Sequence[Root], *outputs: Path) -> Root | None:
    for root in metadata:
        protected = root.path.resolve()
        if any(path.resolve().is_relative_to(protected) or path.parent.resolve().is_relative_to(protected)
               for path in outputs):
            return root
    return None


def verification_problem(metadata: Sequence[Root], before: dict[str, Snapshot],
                         report: Callable[[str], None]) -> str | None:
    """Why the scan must be discarded, or None when every metadata root held still enough.

    Synced folders (OneDrive, SharePoint) keep changing while a scan runs, so a few added, removed or
    touched entries are accepted: the listing keeps what it saw and the next scan picks them up. Two
    things still discard the scan: a cloud-only file becoming local, because that is what opening a
    placeholder does and the scan promises not to, and more change than a background sync makes.
    """
    problems = []
    for root in metadata:
        after = metadata_snapshot(root.path)
        diff = compare_snapshots(before[root.label], after)
        report(f"{root.label}: {len(after)} entries, cloud-only files {cloud_only_count(before[root.label])} "
               f"before and {cloud_only_count(after)} after; {diff.total} changed ({diff.added} added, "
               f"{diff.removed} removed, {diff.modified} modified, {diff.downloaded} downloaded)")
        if diff.downloaded:
            problems.append(f"{root.label}: {diff.downloaded} cloud-only files became local during the scan. "
                            "The scan never opens files, but it cannot tell what did; scan again once nothing is "
                            "being opened there.")
        elif diff.total > SYNC_TOLERANCE:
            problems.append(f"{root.label}: {diff.total} entries changed during the scan, more than the "
                            f"{SYNC_TOLERANCE} a background sync usually touches. Scan again when it settles.")
        elif diff.total:
            report(f"{root.label}: accepted {diff.total} changes made while the scan ran, as a sync does; "
                   "the next scan picks them up")
    return " ".join(problems) or None


def cloud_only_count(snap: Snapshot) -> int:
    return sum(1 for _, _, attrs in snap.values() if attrs & CLOUD_ONLY)
