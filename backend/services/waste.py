"""Waste in the chosen folders: one list grouped by kind, each item with its reason and how sure (plan slice M6).

Kinds, in the order the list shows them:

- ``generated``: build output, caches and graph builds committed to git, and files a project's own
  ``.gitignore`` leaves out that are still committed.
- ``copies``: copy groups from the copy scan that touch the chosen folders, and extra git worktrees of a
  chosen project, ranked by what could be lost: work held nowhere else first, clean duplicates after.
- ``orphan_documents``: documents no other file in the project names.
- ``orphan_code``: code files no other file in the project names (no import, script or config line).
- ``uncalled``: functions whose name appears nowhere else in the project's code. Always "worth a look":
  code can be called in ways a text search cannot see (a framework, a decorator, another project).

How sure: ``sure`` (rebuildable or a clean duplicate), ``likely`` (looks like waste; check before
removing), ``worth a look`` (may be waste, or may hold work or be used in a way the check cannot see).

Read-only. Git runs with ``GIT_OPTIONAL_LOCKS=0`` so it never rewrites an index; files are read, never
changed; cloud-only files and folders in a synced location are never opened; nothing is written inside
a chosen folder. The answer is kept in the cockpit's state for ``KEEP_FOR``.
"""

from __future__ import annotations

import bisect
import os
import re
import sqlite3
import subprocess
import time
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath

from . import findings as fs
from . import working_copies as wc
from .kept_answer import kept_answer
from .lookup_index import synced_root
from .lookup_query import open_index
from .working_copy_report import copy_report

KINDS = ("generated", "copies", "orphan_documents", "orphan_code", "uncalled")
TITLES = {
    "generated": "Build output and caches in git",
    "copies": "Stale and duplicate copies",
    "orphan_documents": "Documents nothing names",
    "orphan_code": "Code files nothing names",
    "uncalled": "Functions nothing calls",
}
SURE_ORDER = {"worth a look": 0, "likely": 1, "sure": 2}  # within copies, what could be lost comes first

MAX_FILE_BYTES = 1_000_000  # larger text files are not read
MAX_TEXT_FILES = 20_000  # text files read per project; the rest are counted as not checked
MAX_LOG_COMMITS = 5_000  # history read for last-change dates; older files get the oldest date seen
MAX_ITEMS = 200  # listed per kind; the rest are counted
MAX_PROJECTS = 40  # git projects found inside one chosen folder that is not itself a project
OLD_DAYS = 90  # unchanged this long, an unnamed document or code file is "likely" rather than "worth a look"
GIT_TIMEOUT_S = 30
KEEP_FOR = timedelta(hours=1)
RULES_VERSION = 1  # raise when a rule changes, so kept answers are checked again

# Output folders committed by mistake. "sure": always rebuildable and of no use in git.
SURE_OUTPUT = {
    "graphify-out": "Graphify's graph build", "node_modules": "installed packages",
    "__pycache__": "Python's compiled cache", ".pytest_cache": "a test cache", ".mypy_cache": "a type-check cache",
    ".ruff_cache": "a lint cache", ".next": "a Next.js build", ".nuxt": "a Nuxt build", ".svelte-kit": "a SvelteKit build",
    ".turbo": "a Turborepo cache", ".parcel-cache": "a Parcel cache", "coverage": "a test coverage report",
    "htmlcov": "a test coverage report", ".venv": "a Python environment", "venv": "a Python environment",
}
# "likely": usually build output, though some projects publish from these on purpose.
LIKELY_OUTPUT = {"dist": "build output", "build": "build output", "out": "build output", "target": "build output"}
JUNK_NAMES = frozenset({".ds_store", "thumbs.db", "desktop.ini"})
JUNK_SUFFIXES = (".pyc", ".pyo")

DOCUMENT_SUFFIXES = frozenset({".md", ".mdx", ".markdown", ".rst", ".adoc"})
STANDARD_DOCUMENTS = frozenset({  # found by their place, not by being named
    "readme", "changelog", "changes", "history", "license", "licence", "copying", "notice", "authors",
    "contributing", "security", "support", "code_of_conduct", "agents", "claude", "gemini", "copilot-instructions",
    "index", "_index", "start_here", "ai_bootstrap",
})
CODE_SUFFIXES = fs.CODE_EXTENSIONS - {".sh", ".bash", ".ps1", ".psm1", ".sql"}  # scripts are run by hand
NOT_CHECKED_FOLDERS = frozenset({  # tests, examples and tooling are entry points or data, not parts to be named
    ".github", ".gitlab", ".husky", ".vscode", ".devcontainer", "test", "tests", "__tests__", "spec", "e2e",
    "fixtures", "__fixtures__", "testdata", "snapshots", "__snapshots__", "examples", "example", "samples",
    "sample", "demo", "scripts", "script", "bin", "tools", "migrations", "templates", "stories", "public",
    "static", "assets",
})
_ENTRY_FILE = re.compile(
    r"^(__init__|__main__|main|index|app|server|cli|conftest|setup|manage|wsgi|asgi|worker|middleware"
    r"|page|layout|route|loading|error|not-found|template|default|head|global-error|instrumentation"
    r"|sw|service-worker|vite-env)\."
    r"|\.(config|conf|setup|stories|story|test|spec|d)\.[^.]+$|^test_|_test\.",
    re.IGNORECASE,
)
_CALLED_BY_TOOL_FILE = re.compile(  # files a test runner or build tool loads and calls into
    r"^(test_|conftest\.)|_test\.|\.(config|conf|setup|test|spec|stories)\.[^.]+$", re.IGNORECASE)
_IDENTIFIER = re.compile(r"[A-Za-z_$][\w$]*")
_HYPHENATED = re.compile(r"[A-Za-z_][\w]*(?:-[A-Za-z_][\w]*)+")  # PowerShell-style names
_CALLED_BY_RUNTIME = frozenset({  # names a language or framework calls by convention
    "main", "setup", "teardown", "setUp", "tearDown", "handler", "handle", "render", "constructor", "init",
    "lifespan", "startup", "shutdown", "configure", "register", "load", "default", "middleware", "loader",
    "action", "generateStaticParams", "generateMetadata", "getServerSideProps", "getStaticProps",
    "getStaticPaths", "pytest_configure", "pytest_addoption", "pytest_collection_modifyitems",
})


class ScopeMissing(ValueError):
    """No folders are chosen, or none of them exists."""


# ---------------------------------------------------------------- projects


@dataclass(frozen=True)
class Project:
    name: str
    root: Path
    repo_id: int | None  # in the lookup index
    index_built: str | None


def _key(path: Path | str) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


def _within(path: Path | str, parent: Path | str) -> bool:
    a, b = _key(path), _key(parent)
    return a == b or a.startswith(b.rstrip(os.sep) + os.sep)


def _git_folder(path: Path) -> bool:
    return (path / ".git").exists()


def _main_working_tree(path: Path) -> bool:
    """A project's own folder: ``.git`` is a folder. In a linked worktree it is a file; those are copies."""
    return (path / ".git").is_dir()


def _inner_projects(folder: Path, excluded: Sequence[str]) -> list[Path]:
    """Git projects one or two levels inside a chosen folder that is not one itself."""
    found: list[Path] = []
    level = [folder]
    for _ in range(2):
        below: list[Path] = []
        for parent in level:
            try:
                entries = sorted(os.scandir(parent), key=lambda e: e.name.lower())
            except OSError:
                continue
            for entry in entries:
                if (entry.name.startswith(".") or entry.name in fs.SKIP_DIRS or not entry.is_dir(follow_symlinks=False)
                        or any(_within(entry.path, gone) for gone in excluded)):
                    continue
                child = Path(entry.path)
                if _main_working_tree(child):
                    found.append(child)
                elif not _git_folder(child):
                    below.append(child)
                if len(found) >= MAX_PROJECTS:
                    return found
        level = below
    return found


def scope_projects(profile: Mapping, conn: sqlite3.Connection | None) -> tuple[list[Project], list[Path]]:
    """The git projects in the chosen folders, and the chosen folders that hold none (plain folders)."""
    chosen = [Path(p) for p in profile.get("included_paths") or [] if Path(p).is_dir()]
    if not chosen:
        raise ScopeMissing("No chosen folder exists. Choose folders on Scope first.")
    excluded = [str(p) for p in profile.get("excluded_paths") or []]
    indexed: dict[str, tuple[str, int, str | None]] = {}
    if conn is not None:
        rows = conn.execute("SELECT r.root, r.name, r.repo_id, m.built_at FROM repos r "
                            "LEFT JOIN repo_meta m ON m.repo_id = r.repo_id").fetchall()
        indexed = {_key(root): (name, repo_id, built) for root, name, repo_id, built in rows}
    projects: dict[str, Project] = {}
    plain: list[Path] = []
    for folder in chosen:
        roots = [folder] if _git_folder(folder) else _inner_projects(folder, excluded)
        if not roots:
            plain.append(folder)
        for root in roots:
            name, repo_id, built = indexed.get(_key(root), (root.name, None, None))
            projects.setdefault(_key(root), Project(name, root, repo_id, built))
    return list(projects.values()), plain


# --------------------------------------------------------------------- git


def _git(folder: Path, *args: str) -> bytes | None:
    try:
        done = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, timeout=GIT_TIMEOUT_S,
                              check=True, env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"})
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout


def _git_paths(folder: Path, *args: str) -> list[str] | None:
    out = _git(folder, *args, "-z")
    if out is None:
        return None
    return [part.decode("utf-8", "replace") for part in out.split(b"\0") if part]


@dataclass(frozen=True)
class History:
    """What git holds: the tracked paths and each one's last commit time (seconds)."""

    tracked: frozenset[str]
    changed: Mapping[str, int]
    oldest: int  # the oldest commit read; files last changed before it get this time

    def when(self, root: Path, path: str) -> tuple[int | None, bool]:
        """When the file last changed, and whether git has it: its last commit, else the file's own time."""
        if path in self.tracked:
            return self.changed.get(path, self.oldest), True
        try:
            return int(os.lstat(root / path).st_mtime), False
        except OSError:
            return None, False


def history(folder: Path, tracked: Sequence[str]) -> History:
    """Last commit times from the newest ``MAX_LOG_COMMITS`` commits."""
    out = _git(folder, "log", f"-n{MAX_LOG_COMMITS}", "--no-renames", "--name-only", "--format=@@%ct")
    changed: dict[str, int] = {}
    when = 0
    for line in (out or b"").decode("utf-8", "replace").splitlines():
        if line.startswith("@@"):
            when = int(line[2:] or 0)
        elif line:
            changed.setdefault(line, when)
    return History(frozenset(tracked), changed, when)


# -------------------------------------------------------------------- items


@dataclass
class Item:
    kind: str
    project: str
    path: str
    what: str
    reason: str
    sure: str
    line: int | None = None
    changed: str | None = None
    size: int | None = None
    files: int | None = None
    examples: list[str] = field(default_factory=list)
    holds_work: bool = False
    link: str | None = None

    def as_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if v not in (None, [], False) or k in ("holds_work",)}


def _iso(seconds: float | None) -> str | None:
    if not seconds:
        return None
    return datetime.fromtimestamp(seconds, timezone.utc).date().isoformat()


def _size_text(size: int) -> str:
    for unit, step in (("GB", 1 << 30), ("MB", 1 << 20), ("KB", 1 << 10)):
        if size >= step:
            return f"{size / step:.1f} {unit}"
    return f"{size} bytes"


def _files_text(count: int) -> str:
    return f"{count:,} file{'' if count == 1 else 's'}"


# --------------------------------------------------------- kind: generated


def _output_folder(parts: Sequence[str]) -> tuple[str, str, str] | None:
    """(folder, sure, what) for a path inside a known output folder."""
    for depth, part in enumerate(parts[:-1]):
        if part in SURE_OUTPUT:
            return "/".join(parts[:depth + 1]) + "/", "sure", SURE_OUTPUT[part]
        if part in LIKELY_OUTPUT:
            return "/".join(parts[:depth + 1]) + "/", "likely", LIKELY_OUTPUT[part]
    return None


def _generated_group(path: str, ignored: set[str]) -> tuple[str, str, str] | None:
    parts = path.split("/")
    found = _output_folder(parts)
    if found:
        return found
    name = parts[-1].lower()
    if name in JUNK_NAMES or name.endswith(JUNK_SUFFIXES):
        return "system and compiled files", "sure", "junk"
    if path in ignored:
        return (parts[0] + "/" if len(parts) > 1 else "top level"), "likely", "ignored"
    return None


def _generated_reason(what: str, sure: str, count: int, size: int) -> str:
    amount = f"{_files_text(count)}, {_size_text(size)}"
    if what == "ignored":
        return f"The project's .gitignore leaves these out, but they are still committed ({amount})."
    if what == "junk":
        return f"System files or compiled Python committed to git ({amount}). Nothing needs them in git."
    if sure == "sure":
        return f"This is {what}, committed to git ({amount}). It can be rebuilt, so git does not need it."
    return f"This looks like {what}, committed to git ({amount}). Some projects publish from it on purpose."


def generated(project: Project, tracked: Sequence[str]) -> list[Item]:
    ignored = set(_git_paths(project.root, "ls-files", "-c", "-i", "--exclude-standard") or ())
    groups: dict[tuple[str, str, str], list[str]] = defaultdict(list)
    for path in tracked:
        group = _generated_group(path, ignored)
        if group:
            groups[group].append(path)
    items = []
    for (folder, sure, what), paths in groups.items():
        size = sum(_size(project.root, p) for p in paths)
        items.append(Item("generated", project.name, folder, folder, _generated_reason(what, sure, len(paths), size),
                          sure, size=size, files=len(paths), examples=paths[:3]))
    return sorted(items, key=lambda i: (-SURE_ORDER[i.sure], -(i.size or 0)))


def _size(root: Path, path: str) -> int:
    try:
        return os.lstat(root / path).st_size
    except OSError:
        return 0


# ------------------------------------------------------------ kind: copies


def _copy_path(handle: str, roots: Mapping[str, Path]) -> Path | None:
    label, _, rel = handle.partition(":")
    base = roots.get(label)
    return base / rel if base is not None else None


def copy_items(report: Mapping, roots: Sequence[wc.Root], chosen: Sequence[Path]) -> tuple[list[Item], int]:
    """Copy groups touching the chosen folders, and how many groups lie wholly outside them."""
    by_label = {root.label: Path(root.path) for root in roots}
    items: list[Item] = []
    outside = 0
    for group in report.get("groups") or []:
        if group.get("review_status") == "dismissed":
            continue
        paths = [_copy_path(c.get("handle", ""), by_label) for c in group.get("copies") or []]
        if not any(p is not None and any(_within(p, f) or _within(f, p) for f in chosen) for p in paths):
            outside += 1
            continue
        items.append(_copy_item(group))
    return items, outside


def _copy_item(group: Mapping) -> Item:
    copies = group.get("copies") or []
    keeper = str(group.get("keeper") or "")
    holding = [c for c in copies if c.get("handle") != keeper and (c.get("unpushed") or c.get("uncommitted"))]
    status = group.get("status")
    sure = "worth a look" if status == "diverged" or holding else "likely" if status == "stale copies" else "sure"
    name = keeper.partition(":")[2].rsplit("/", 1)[-1] or keeper
    others = [c["handle"].partition(":")[2] for c in copies if c.get("handle") != keeper]
    reason = str(group.get("summary") or status)
    if holding:
        reason += f". {len(holding)} of the other copies hold uncommitted or unpushed work."
    return Item("copies", name, keeper.partition(":")[2], f"{len(copies)} copies of {name}", reason, sure,
                files=len(copies), examples=others[:3], holds_work=bool(holding),
                link="#findings")


def _worktree_blocks(project: Project) -> Iterator[dict[str, str]]:
    out = _git(project.root, "worktree", "list", "--porcelain")
    block: dict[str, str] = {}
    for line in (out or b"").decode("utf-8", "replace").splitlines() + [""]:
        if not line:
            if block:
                yield block
            block = {}
            continue
        key, _, value = line.partition(" ")
        block[key] = value or "yes"


def worktrees(project: Project) -> list[Item]:
    """The project's extra git worktrees: ones holding work first, clean merged ones last."""
    blocks = list(_worktree_blocks(project))
    if not blocks or _key(blocks[0].get("worktree", "")) != _key(project.root):
        return []  # the first block is the main working tree; anything else means git could not say
    main_branch = blocks[0].get("branch", "HEAD")
    return [_worktree_item(project, block, main_branch) for block in blocks[1:]]


def _worktree_item(project: Project, block: Mapping[str, str], main_branch: str) -> Item:
    path = Path(block.get("worktree", ""))
    branch = block.get("branch", "").removeprefix("refs/heads/") or "a detached commit"
    what = f"worktree on {branch}"
    if "prunable" in block or not path.is_dir():
        return Item("copies", project.name, str(path), what, "Git still lists this worktree, but its folder is gone. "
                    "`git worktree prune` clears the record.", "sure")
    if synced_root(path):
        return Item("copies", project.name, str(path), what, "An extra worktree in a synced folder; it was not read, "
                    "so whether it holds work is unknown.", "worth a look", holds_work=True)
    status = _git_paths(path, "status", "--porcelain")
    # commits that neither a remote nor the main branch holds: lost if the worktree goes
    unpushed = (_git(path, "rev-list", "--count", "HEAD", "--not", "--remotes", main_branch) or b"0").strip()
    merged = _git(project.root, "merge-base", "--is-ancestor", block.get("HEAD", "HEAD"), main_branch) is not None
    work = _worktree_work(len(status or ()), int(unpushed or 0), status is None)
    if work:
        return Item("copies", project.name, str(path), what, f"An extra worktree that holds {work}.", "worth a look",
                    holds_work=True)
    if merged:
        return Item("copies", project.name, str(path), what, "An extra worktree with nothing uncommitted, "
                    "and its branch is already merged into the main one.", "sure")
    return Item("copies", project.name, str(path), what, "An extra worktree with nothing uncommitted or unpushed; "
                "its branch is not merged into the main one.", "likely")


def _worktree_work(uncommitted: int, unpushed: int, unknown: bool) -> str:
    parts = []
    if unknown:
        parts.append("work git could not read")
    if uncommitted:
        parts.append(f"{uncommitted} uncommitted change{'' if uncommitted == 1 else 's'}")
    if unpushed:
        parts.append(f"{unpushed} commit{'' if unpushed == 1 else 's'} on no remote or main branch")
    return " and ".join(parts)


# ------------------------------------------------------------- text reading


_WORD = re.compile(r"[\w$]+")  # the same characters as _word_char


@dataclass
class Texts:
    """A project's text files, lower-cased into one block so a name can be looked for across all of them.

    Looking for a file's name in the whole block once per file took minutes on a project of thousands of
    files, so the first look notes, for every word in this project's file names, which files hold that
    word whole; a name is then looked for only in the files that hold all of its words.
    """

    files: dict[str, str]
    not_read: int
    blob: str = ""
    starts: list[int] = field(default_factory=list)
    order: list[str] = field(default_factory=list)
    _holders: dict[str, set[int]] | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        pieces, position = [], 0
        for path, text in self.files.items():
            self.starts.append(position)
            self.order.append(path)
            pieces.append(text.lower())
            position += len(text) + 1
        self.blob = "\0".join(pieces)

    def _owner(self, at: int) -> str:
        return self.order[bisect.bisect_right(self.starts, at) - 1]

    def _text(self, number: int) -> str:
        end = self.starts[number + 1] - 1 if number + 1 < len(self.starts) else len(self.blob)
        return self.blob[self.starts[number]:end]

    def _word_holders(self) -> dict[str, set[int]]:
        """For each word in a file name here (as named, or with spaces as %20), the files holding it whole."""
        if self._holders is None:
            wanted: set[str] = set()
            for path in self.order:
                name = PurePosixPath(path).name.lower()
                wanted.update(_WORD.findall(name))
                wanted.update(_WORD.findall(name.replace(" ", "%20")))
            holders: dict[str, set[int]] = {word: set() for word in wanted}
            for number in range(len(self.order)):
                for word in wanted.intersection(_WORD.findall(self._text(number))):
                    holders[word].add(number)
            self._holders = holders
        return self._holders

    def named_elsewhere(self, names: Sequence[str], own: str) -> bool:
        """Whether any of ``names`` appears as a whole word in a file other than ``own``."""
        holders = self._word_holders()
        for name in names:
            needle = name.lower()
            words = _WORD.findall(needle)
            if not words or any(word not in holders for word in words):
                if self._in_block(needle, own):  # not a file-name word: look through every file
                    return True
                continue
            for number in set.intersection(*(holders[word] for word in words)):
                if self.order[number] != own and _holds(self._text(number), needle):
                    return True
        return False

    def _in_block(self, needle: str, own: str) -> bool:
        at = self.blob.find(needle)
        while at != -1:
            if _bounded(self.blob, at, len(needle)) and self._owner(at) != own:
                return True
            at = self.blob.find(needle, at + 1)
        return False


def _holds(text: str, needle: str) -> bool:
    at = text.find(needle)
    while at != -1:
        if _bounded(text, at, len(needle)):
            return True
        at = text.find(needle, at + 1)
    return False


def _word_char(ch: str) -> bool:
    return ch.isalnum() or ch in "_$"


def _bounded(text: str, at: int, length: int) -> bool:
    before = text[at - 1] if at else " "
    after = text[at + length] if at + length < len(text) else " "
    return not _word_char(before) and not _word_char(after)


def read_texts(project: Project, listed: Sequence[str]) -> Texts:
    files: dict[str, str] = {}
    not_read = 0
    for path in listed:
        if not fs.wanted_path(path):
            continue
        if len(files) >= MAX_TEXT_FILES:
            not_read += 1
            continue
        text = _read(project.root / path)
        if text is None:
            not_read += 1
        else:
            files[path] = text
    return Texts(files, not_read)


def _read(path: Path) -> str | None:
    try:
        stat = os.lstat(path)
        if stat.st_mode & 0o170000 != 0o100000 or wc.stat_attrs(stat) & wc.CLOUD_ONLY or stat.st_size > MAX_FILE_BYTES:
            return None
        raw = path.read_bytes()
    except OSError:
        return None
    if b"\0" in raw[:8192]:
        return None
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def _checked_place(path: str) -> bool:
    parts = PurePosixPath(path).parts
    return not any(part.lower() in NOT_CHECKED_FOLDERS or part.startswith(".") for part in parts[:-1])


def _sureness(changed: int | None, now: float) -> str:
    return "likely" if changed and now - changed > OLD_DAYS * 86400 else "worth a look"


# ----------------------------------------------- kinds: orphan files


def orphan_documents(project: Project, texts: Texts, git: History, now: float) -> list[Item]:
    items = []
    for path in texts.files:
        pure = PurePosixPath(path)
        stem = pure.stem.lower()
        if (pure.suffix.lower() not in DOCUMENT_SUFFIXES or stem in STANDARD_DOCUMENTS or "template" in stem
                or not _checked_place(path)):
            continue
        names = [pure.name, pure.name.replace(" ", "%20")] + ([pure.stem] if len(pure.stem) >= 6 else [])
        if texts.named_elsewhere(names, path):
            continue
        changed, committed = git.when(project.root, path)
        reason = "No other file in the project names this document." + ("" if committed else " It is not committed.")
        items.append(Item("orphan_documents", project.name, path, pure.name, reason,
                          _sureness(changed, now) if committed else "worth a look", changed=_iso(changed)))
    return sorted(items, key=lambda i: (i.changed or "", i.path))


def orphan_code(project: Project, texts: Texts, git: History, now: float) -> list[Item]:
    items = []
    for path in texts.files:
        pure = PurePosixPath(path)
        if (pure.suffix.lower() not in CODE_SUFFIXES or _ENTRY_FILE.search(pure.name) or not _checked_place(path)
                or len(pure.stem) < 3):
            continue
        if texts.named_elsewhere([pure.name, pure.stem], path):
            continue
        changed, committed = git.when(project.root, path)
        reason = f"No import, script or config in the project names {pure.stem}." + (
            "" if committed else " It is not committed.")
        items.append(Item("orphan_code", project.name, path, pure.name, reason,
                          _sureness(changed, now) if committed else "worth a look", changed=_iso(changed)))
    return sorted(items, key=lambda i: (i.changed or "", i.path))


# ------------------------------------------------------- kind: uncalled


_USE_LINKS = ("calls", "indirect_call", "imports", "imports_from", "references", "uses", "re_exports",
              "dynamic_import", "inherits", "implements", "triggers", "dispatches_to", "executes")


def _code_words(texts: Texts) -> Counter:
    words: Counter = Counter()
    for path, text in texts.files.items():
        if PurePosixPath(path).suffix.lower() in fs.DOC_EXTENSIONS:
            continue
        words.update(_IDENTIFIER.findall(text))
        if "-" in text:
            words.update(_HYPHENATED.findall(text))
    return words


def _candidate_name(label: str) -> str | None:
    """The plain name of a function the check can judge, or None for one a runtime calls by convention."""
    method = label.startswith(".")
    name = label.removesuffix("()").lstrip(".")
    if (len(name) < 3 or name.startswith("__") or name.lower().startswith("test") or name in _CALLED_BY_RUNTIME
            or (method and not name.startswith("_"))):
        return None  # public methods are often called by a framework or through a base class
    return name


def _definition_line(text: str, name: str) -> int | None:
    pattern = re.compile(rf"(?<![\w$-]){re.escape(name)}(?![\w$-])")
    for number, line in enumerate(text.splitlines(), start=1):
        if pattern.search(line):
            return number
    return None


def _decorated_or_exported(lines: Sequence[str], number: int) -> bool:
    """A decorator above the definition, or a default export: a framework calls it."""
    if "export default" in lines[number - 1]:
        return True
    for line in reversed(lines[max(0, number - 8):number - 1]):
        stripped = line.strip()
        if stripped.startswith("@"):
            return True
        if not stripped or stripped.endswith((":", "{", "}", ";")):
            return False
    return False


def uncalled(project: Project, texts: Texts, conn: sqlite3.Connection | None) -> list[Item]:
    if conn is None or project.repo_id is None:
        return []
    rows = conn.execute(
        f"SELECT n.label, n.path FROM nodes n WHERE n.repo_id = ? AND n.file_type = 'code' AND n.label LIKE '%()' "
        f"AND NOT EXISTS (SELECT 1 FROM links l WHERE l.dst = n.node_id AND l.relation IN "
        f"({','.join('?' * len(_USE_LINKS))}))", (project.repo_id, *_USE_LINKS)).fetchall()
    words = _code_words(texts)
    items: dict[tuple[str, str], Item] = {}
    for label, path in rows:
        name = _candidate_name(label)
        text = texts.files.get(path)
        if name is None or text is None or words.get(name, 0) != 1 or not _checked_place(path):
            continue  # gone since the index was built, or its name appears more than once
        if _CALLED_BY_TOOL_FILE.search(PurePosixPath(path).name):
            continue
        line = _definition_line(text, name)
        if line is None or _decorated_or_exported(text.splitlines(), line):
            continue
        items[(path, name)] = Item("uncalled", project.name, path, f"{name}()",
                                   "Defined here, but its name appears nowhere else in the project's code.",
                                   "worth a look", line=line)
    return sorted(items.values(), key=lambda i: (i.path, i.line or 0))


# -------------------------------------------------------------------- check


@dataclass
class _Kind:
    items: list[Item] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _project_kinds(project: Project, conn: sqlite3.Connection | None, kinds: dict[str, _Kind], now: float) -> int:
    """Add one project's items to ``kinds``; returns the text files it could not read."""
    if synced_root(project.root):
        kinds["generated"].notes.append(f"{project.name} is in a synced folder, so its files were not read.")
        return 0
    tracked = _git_paths(project.root, "ls-files") or []
    new = _git_paths(project.root, "ls-files", "--others", "--exclude-standard") or []
    kinds["generated"].items += generated(project, tracked)
    kinds["copies"].items += worktrees(project)
    texts = read_texts(project, sorted({*tracked, *new}))
    git = history(project.root, tracked)
    kinds["orphan_documents"].items += orphan_documents(project, texts, git, now)
    kinds["orphan_code"].items += orphan_code(project, texts, git, now)
    if project.repo_id is None:
        kinds["uncalled"].notes.append(f"{project.name} is not in the lookup index, so its functions were not checked.")
    else:
        kinds["uncalled"].items += uncalled(project, texts, conn)
        kinds["uncalled"].notes.append(f"{project.name}: functions as of the index built "
                                       f"{(project.index_built or '')[:10]}; newer ones are not checked yet.")
    return texts.not_read


def _kind_answer(kind: str, found: _Kind) -> dict:
    items = found.items
    if kind == "copies":
        items = sorted(items, key=lambda i: (SURE_ORDER[i.sure], not i.holds_work, i.project, i.path))
    return {"kind": kind, "title": TITLES[kind], "count": len(items), "items": [i.as_dict() for i in items[:MAX_ITEMS]],
            "more": max(0, len(items) - MAX_ITEMS), "notes": found.notes,
            "sure": dict(Counter(i.sure for i in items))}


def check(profile: Mapping, conn: sqlite3.Connection | None, copies_report: Mapping, copy_roots: Sequence[wc.Root],
          *, clock: Callable[[], float] = time.time) -> dict:
    """Every waste item in the chosen folders, grouped by kind."""
    started = time.perf_counter()
    projects, plain = scope_projects(profile, conn)
    kinds = {kind: _Kind() for kind in KINDS}
    now = clock()
    not_read = sum(_project_kinds(project, conn, kinds, now) for project in projects)
    copies, outside = copy_items(copies_report, copy_roots, [Path(p) for p in profile.get("included_paths") or []])
    kinds["copies"].items = copies + kinds["copies"].items
    if copies_report.get("status") != "ok":
        kinds["copies"].notes.append(str(copies_report.get("reason") or "No copy scan yet."))
    elif outside:
        kinds["copies"].notes.append(f"{outside} more copy group{'' if outside == 1 else 's'} lie outside the chosen "
                                     "folders; see Stale copies.")
    if plain:
        kinds["orphan_documents"].notes.append(
            f"{len(plain)} chosen folder{'' if len(plain) == 1 else 's'} hold no git project; business documents "
            "rarely name each other, so they are checked for copies only.")
    answer = [_kind_answer(kind, kinds[kind]) for kind in KINDS]
    return {
        "root": profile.get("root"),
        "projects": [{"name": p.name, "path": str(p.root), "indexed": p.repo_id is not None,
                      "index_built": p.index_built} for p in projects],
        "plain": [str(p) for p in plain],
        "kinds": answer,
        "total": sum(k["count"] for k in answer),
        "not_read": not_read,
        "copy_scan": copies_report.get("scanned_at"),
        "seconds": round(time.perf_counter() - started, 1),
    }


# ------------------------------------------------------------------- output


def lines(result: Mapping, kind: str | None = None) -> Iterator[str]:
    """The answer as short lines for an agent: one per item, grouped by kind."""
    names = ", ".join(p["name"] for p in result.get("projects") or []) or "no git projects"
    yield f"waste in the chosen folders ({names}): {result.get('total', 0)} items"
    for group in result.get("kinds") or []:
        if kind and group["kind"] != kind:
            continue
        yield ""
        yield f"{group['title']} [{group['kind']}]: {group['count']}"
        for item in group["items"]:
            place = f"{item['path']}:{item['line']}" if item.get("line") else item["path"]
            what = "" if item["what"] in item["path"] else f" {item['what']}"
            yield f"  {item['sure']}: {item['project']} {place}{what}: {item['reason']}"
            if item.get("examples"):
                yield f"    for example: {', '.join(item['examples'])}"
            if item.get("choice") or item.get("suggested"):
                said = [f"owner chose {item['choice']}" if item.get("choice") else "",
                        f"suggested {item['suggested']}" if item.get("suggested") else ""]
                yield f"    {'; '.join(s for s in said if s)}"
        if group["more"]:
            yield f"  ... {group['more']} more (--json lists the first {MAX_ITEMS})"
        if group.get("ignored"):
            yield f"  {group['ignored']} ignored by the owner (left out above)"
        for note in group["notes"]:
            yield f"  note: {note}"
    yield ""
    yield "options with cost and benefit for one item: python -m backend.lookup suggest PATH [--ask]"
    yield (f"checked {str(result.get('checked_at', ''))[:16].replace('T', ' ')} in {result.get('seconds')} s; "
           "kept for an hour (--refresh checks again). The cockpit only reports: removing anything stays with you.")


def _copy_roots(index_file: Path) -> list[wc.Root]:
    try:
        return wc.load_roots(wc.roots_path(index_file))
    except (OSError, ValueError):
        return []  # no copy scan set up: the copies kind says so through the copy report


def saved_check(
    profile: Mapping,
    index_file: Path,
    reviews: Mapping[str, dict],
    cache_file: Path,
    write_json_atomic: Callable[[Path, object], None],
    *,
    refresh: bool = False,
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    compute: Callable[[], dict] | None = None,
) -> dict:
    """The waste list for ``profile``, kept in ``cache_file`` for ``KEEP_FOR``. Carries ``checked_at``.

    Reads the lookup index (read-only) for functions and the copy scan's report for copies; ``reviews``
    are the owner's copy-group reviews, so a dismissed group stays out.
    """
    def fresh() -> dict:
        conn = open_index(index_file)
        try:
            return check(profile, conn, copy_report(index_file, dict(reviews)), _copy_roots(index_file))
        finally:
            if conn is not None:
                conn.close()

    return kept_answer(cache_file, {"rules": RULES_VERSION, "profile": dict(profile)}, KEEP_FOR, compute or fresh,
                       write_json_atomic, refresh=refresh, now=now)
