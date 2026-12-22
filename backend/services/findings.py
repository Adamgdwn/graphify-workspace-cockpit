"""Overlap and gap findings across the repositories in the lookup index (Chunk 9).

``scan`` reads the tracked text files of every indexed repository, finds
overlaps in tiers, runs the named gap checks, and replaces the findings tables
in one transaction. Only hashes, locations and scores are stored, and files
that look like secrets are never opened.

Overlap tiers. Each skips what an earlier tier already explains:

1. ``exact_file``: identical files (line endings and trailing spaces ignored).
2. ``exact_section``: identical Markdown sections in different files.
3. ``token_clone``: code files that share runs of tokens. String and number
   literals are normalised, and comment-only lines are dropped.
4. ``near_duplicate``: documents that share most of their word runs.
5. ``semantic`` (only when asked): documents with similar meaning and no
   shared wording, from local embeddings (``semantic_findings.py``). This is
   the one tier whose text leaves the process, and only to a local Ollama.

Tiers 3 and 4 use winnowing: a file's fingerprints are the smallest hash in
each window of k-gram hashes. A fingerprint found in many files is treated as
boilerplate and ignored.

Gaps are failed checks. Each check is a named expectation. It applies to every
repository unless the manifest beside the index skips it, and the manifest
can add the optional checks. The checks are about code projects, so a plain
folder skips them all.

A repository's files are its tracked files (``git ls-files``). A plain folder,
one that is not a git repository (slice M2), is walked instead under the same
rules: generated folders, likely secrets and minified files are left out, and
so are hidden entries, links and cloud-only files, because reading a
cloud-only file downloads it. The walk opens no file.

When one indexed folder holds another, a file belongs to the deepest one, so
nothing is compared with itself. Folders excluded on Scope are left out of the
indexed folder that holds them.

A baseline file beside the index records the fingerprints already known, so
that answers can show only new findings.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import subprocess
import tempfile
from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from functools import lru_cache
from itertools import combinations
from pathlib import Path, PurePosixPath
from typing import Callable, Iterable, Iterator, Literal, Mapping, Protocol, Sequence

from . import lookup_query as lq

MAX_FILE_BYTES = 1_000_000
MIN_FILE_CHARS = 200  # shorter files are too generic to report as copies
MIN_SECTION_CHARS = 400
CODE_K, CODE_WINDOW = 40, 8  # tokens per fingerprint; winnowing window
DOC_K, DOC_WINDOW = 12, 6  # words per fingerprint; winnowing window
CODE_MIN_SHARED = 15  # fingerprints in a code block: roughly 100 tokens, as copy-paste detectors use
DOC_MIN_SHARED = 5  # fingerprints in a document block; the share rule below does the filtering
BOILERPLATE_FILES = 50  # a fingerprint in more files than this is ignored
NEAR_DUPLICATE_SCORE = 0.5  # share of the smaller document's fingerprints
GIT_TIMEOUT_S = 60
MAX_FOLDER_FILES = 50_000  # files listed from one plain folder; the walk stops there
FOLDER_COPY = "folder_copy"  # findings written by the copy scan (working_copies.py), not by this one
DOCUMENT_COPY = "document_copy"  # documents with the same text, written by document_text.py
DOCUMENT_NEAR = "document_near"  # documents sharing most of their wording, written by document_text.py
OTHER_SCANS = (FOLDER_COPY, DOCUMENT_COPY, DOCUMENT_NEAR)  # kept when this scan replaces its findings

Method = Literal["exact_file", "exact_section", "token_clone", "near_duplicate", "semantic"]
CheckStatus = Literal["pass", "fail", "skip", "unknown"]

CODE_EXTENSIONS = frozenset({
    ".py", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".go", ".rs", ".java", ".kt", ".cs", ".rb", ".php",
    ".sh", ".bash", ".ps1", ".psm1", ".sql", ".c", ".h", ".cc", ".cpp", ".hpp", ".swift", ".vue", ".svelte",
    ".css", ".scss",
})
DOC_EXTENSIONS = frozenset({".md", ".mdx", ".markdown", ".txt", ".rst", ".adoc"})
OTHER_EXTENSIONS = frozenset({".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".html", ".htm", ".xml"})
SKIP_DIRS = frozenset({
    "graphify-out", "node_modules", ".git", "dist", "build", ".next", "vendor", "__pycache__", ".venv", "venv",
    "coverage",
})
SKIP_NAMES = frozenset({
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "cargo.lock", "uv.lock", "composer.lock",
    "gemfile.lock",
})
_SECRET_NAME = re.compile(
    r"^\.env|\.(pem|key|p12|pfx|crt|cer|keystore|jks)$|^id_(rsa|dsa|ecdsa|ed25519)|secret|credential"
    r"|^\.(npmrc|pypirc|netrc)$",
    re.IGNORECASE,
)
_MINIFIED = re.compile(r"\.min\.(js|css)$|\.map$", re.IGNORECASE)


# -------------------------------------------------------------------- types


@dataclass(frozen=True)
class Location:
    repo: str
    path: str = ""  # empty for a finding about a whole repository
    start: int | None = None
    end: int | None = None

    def handle(self) -> str:
        return lq.location_handle(self.repo, self.path, self.start, self.end)


@dataclass(frozen=True)
class Finding:
    kind: Literal["overlap", "gap"]
    method: str
    fingerprint: str
    locations: tuple[Location, ...]
    score: float
    action: str
    detail: str


@dataclass(frozen=True)
class SourceFile:
    """One readable text file. ``text`` has LF line endings and no trailing spaces."""

    repo: str
    path: str
    text: str

    @property
    def key(self) -> str:
        return f"{self.repo}:{self.path}"

    @property
    def category(self) -> Literal["code", "doc", "other"]:
        suffix = PurePosixPath(self.path).suffix.lower()
        if suffix in CODE_EXTENSIONS:
            return "code"
        return "doc" if suffix in DOC_EXTENSIONS else "other"


@dataclass(frozen=True)
class RepoListing:
    """A repository's tracked paths, or a plain folder's files; ``paths`` None when they could not be listed."""

    name: str
    root: Path
    paths: tuple[str, ...] | None
    git: bool = True

    @property
    def stopped(self) -> bool:
        """The walk of a plain folder reached its limit, so later files are not listed."""
        return not self.git and self.paths is not None and len(self.paths) >= MAX_FOLDER_FILES


@dataclass(frozen=True)
class Check:
    name: str
    expectation: str
    action: str
    test: Callable[[RepoListing, dict[str, tuple[str, ...]]], bool | None]
    default: bool = True


@dataclass(frozen=True)
class Manifest:
    checks: tuple[str, ...]
    skip: dict[str, frozenset[str]] = field(default_factory=dict)
    add: dict[str, frozenset[str]] = field(default_factory=dict)

    def applies(self, repo: str, check: str) -> bool:
        wanted = check in self.checks or check in self.add.get(repo, frozenset())
        return wanted and check not in self.skip.get(repo, frozenset())


@dataclass(frozen=True)
class ScanResult:
    findings: tuple[Finding, ...]
    checks: dict[tuple[str, str], CheckStatus]
    files_read: int
    files_skipped: int
    unlisted: tuple[str, ...]  # repositories git could not list
    scanned_at: str
    semantic: str = "off"  # the semantic tier's status line
    compared: Mapping[str, int] = field(default_factory=dict)  # files read per listed repository
    stopped: tuple[str, ...] = ()  # plain folders listed only up to MAX_FOLDER_FILES


# --------------------------------------------------------------------- scan


class SemanticOutcome(Protocol):
    """What the semantic tier returns (``semantic_findings.SemanticResult``)."""

    findings: tuple[Finding, ...]
    status: str


SemanticTier = Callable[[Sequence[SourceFile], Sequence[Finding]], SemanticOutcome]


def scan(conn: sqlite3.Connection, manifest: Manifest | None = None,
         semantic: SemanticTier | None = None, excluded: Iterable[Path] = ()) -> ScanResult:
    """Scan every indexed repository and replace the stored findings.

    ``semantic`` (``semantic_findings.make_tier``) adds the embedding tier
    after the others; without it the tier is recorded as off. ``excluded`` are
    the folders left out on Scope.
    """
    manifest = manifest or default_manifest()
    rows = conn.execute("SELECT name, root FROM repos ORDER BY name").fetchall()
    listings = [list_repo(name, Path(root)) for name, root in rows]
    files, skipped = read_files(own_files(listings, excluded))
    statuses = run_checks(listings, manifest, lq.repo_problems(conn))
    overlaps = find_overlaps(files)
    semantic_status = "off"
    if semantic is not None:
        tier = semantic(files, overlaps)
        overlaps += tier.findings
        semantic_status = tier.status
    result = ScanResult(
        findings=tuple(overlaps + gap_findings(statuses)),
        checks=statuses,
        files_read=len(files),
        files_skipped=skipped,
        unlisted=tuple(listing.name for listing in listings if listing.paths is None),
        scanned_at=datetime.now(tz=timezone.utc).isoformat(timespec="seconds"),
        semantic=semantic_status,
        compared=_files_per_repo(listings, files),
        stopped=tuple(listing.name for listing in listings if listing.stopped),
    )
    write_findings(conn, result)
    return result


def own_files(listings: Sequence[RepoListing], excluded: Iterable[Path] = ()) -> list[RepoListing]:
    """The listings with each file in one place only: a file inside another listed repository belongs to
    that one, and a folder in ``excluded`` is left out of the repository that holds it."""
    inner = [_folder_key(listing.root) for listing in listings if listing.paths is not None]
    inner += [_folder_key(path) for path in excluded]
    trimmed = []
    for listing in listings:
        base = _folder_key(listing.root)
        taken = tuple(folder[len(base):] for folder in inner if folder != base and folder.startswith(base))
        if taken and listing.paths:
            paths = tuple(p for p in listing.paths if not os.path.normcase(os.path.normpath(p)).startswith(taken))
            listing = replace(listing, paths=paths)
        trimmed.append(listing)
    return trimmed


def _folder_key(path: Path) -> str:
    """A folder's path for prefix comparison, ending in one separator."""
    return os.path.normcase(os.path.realpath(path)).rstrip(os.sep) + os.sep


def _files_per_repo(listings: Iterable[RepoListing], files: Iterable[SourceFile]) -> dict[str, int]:
    """How many files were read from each repository that could be listed."""
    read = Counter(file.repo for file in files)
    return {listing.name: read[listing.name] for listing in listings if listing.paths is not None}


def is_git_folder(root: Path) -> bool:
    """A git working tree: ``.git`` is a folder, or a file in a linked worktree."""
    return (root / ".git").exists()


def list_repo(name: str, root: Path) -> RepoListing:
    if not is_git_folder(root):
        return RepoListing(name, root, list_folder(root), git=False)
    try:
        done = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z"], capture_output=True, timeout=GIT_TIMEOUT_S, check=True
        )
    except (OSError, subprocess.SubprocessError):
        return RepoListing(name, root, None)
    paths = tuple(sorted(part.decode("utf-8", "replace") for part in done.stdout.split(b"\0") if part))
    return RepoListing(name, root, paths)


def list_folder(root: Path, limit: int = MAX_FOLDER_FILES) -> tuple[str, ...] | None:
    """A plain folder's files worth comparing, from directory listings alone; None when it cannot be read."""
    from . import working_copies as wc  # working_copies imports this module

    if not root.is_dir():
        return None
    skipped_attrs = wc._HIDDEN | wc._SYSTEM | wc.CLOUD_ONLY
    found: list[str] = []
    stack: list[tuple[Path, str]] = [(root, "")]
    while stack and len(found) < limit:
        path, rel = stack.pop()
        try:
            with os.scandir(path) as listing:
                entries = sorted(listing, key=lambda entry: entry.name)
        except OSError:
            continue
        for entry in entries:
            if entry.name.startswith(".") or wc._link(entry):
                continue
            # The listing carries the attributes on Windows; elsewhere this is lstat. Neither opens the file.
            if wc.stat_attrs(entry.stat(follow_symlinks=False)) & skipped_attrs:
                continue
            child = f"{rel}/{entry.name}" if rel else entry.name
            if entry.is_dir(follow_symlinks=False):
                if entry.name.lower() not in SKIP_DIRS and not _SECRET_NAME.search(entry.name):
                    stack.append((Path(entry.path), child))
            elif wanted_path(child):
                found.append(child)
    return tuple(sorted(found[:limit]))


def read_files(listings: Iterable[RepoListing]) -> tuple[list[SourceFile], int]:
    """Readable text files from every listing, and how many tracked files were skipped."""
    files: list[SourceFile] = []
    skipped = 0
    for listing in listings:
        for path in listing.paths or ():
            text = _read_text(listing.root, path) if wanted_path(path) else None
            if text is None:
                skipped += 1
            else:
                files.append(SourceFile(listing.name, path, text))
    return files, skipped


def wanted_path(path: str) -> bool:
    """A tracked path worth comparing: a known text type, not generated, never a likely secret."""
    pure = PurePosixPath(path)
    name = pure.name.lower()
    if any(part in SKIP_DIRS for part in pure.parts[:-1]) or name in SKIP_NAMES:
        return False
    if _SECRET_NAME.search(name) or _MINIFIED.search(name):
        return False
    return pure.suffix.lower() in CODE_EXTENSIONS | DOC_EXTENSIONS | OTHER_EXTENSIONS


def _read_text(root: Path, path: str) -> str | None:
    full = root / path
    try:
        if full.is_symlink() or not full.is_file() or full.stat().st_size > MAX_FILE_BYTES:
            return None
        raw = full.read_bytes()
    except OSError:
        return None
    if b"\0" in raw[:8192]:
        return None
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return "\n".join(line.rstrip() for line in text.replace("\r\n", "\n").split("\n"))


# ----------------------------------------------------------------- overlaps


def find_overlaps(files: Sequence[SourceFile]) -> list[Finding]:
    """Every overlap tier, in order; later tiers skip pairs an earlier tier explains."""
    exact, group_of = _exact_files(files)
    docs = [f for f in files if f.category == "doc"]
    code = [f for f in files if f.category == "code"]
    near = _near_duplicates(docs, group_of)
    near_pairs = {frozenset(pair) for finding in near
                  for pair in combinations((f"{loc.repo}:{loc.path}" for loc in finding.locations), 2)}
    sections = _exact_sections(docs, group_of, near_pairs)
    clones = _token_clones(code, group_of)
    return exact + sections + clones + near


def fingerprint(method: str, *parts: str) -> str:
    return f"{method}:{hashlib.sha256(chr(31).join(parts).encode()).hexdigest()[:16]}"


def _spans_repos(locations: Sequence[Location]) -> bool:
    return len({loc.repo for loc in locations}) > 1


def _exact_files(files: Sequence[SourceFile]) -> tuple[list[Finding], dict[str, int]]:
    by_hash: dict[str, list[SourceFile]] = defaultdict(list)
    for source in files:
        if len(source.text.strip()) >= MIN_FILE_CHARS:
            by_hash[hashlib.sha256(source.text.encode()).hexdigest()].append(source)
    findings: list[Finding] = []
    group_of: dict[str, int] = {}
    for group, members in enumerate(m for m in by_hash.values() if len(m) > 1):
        group_of.update((member.key, group) for member in members)
        locations = tuple(Location(m.repo, m.path) for m in sorted(members, key=lambda m: m.key))
        action = ("Keep one source and copy from it, or accept as an intended copy."
                  if _spans_repos(locations) else "Delete the extra copy or import it from one place.")
        findings.append(Finding("overlap", "exact_file", fingerprint("exact_file", *(m.key for m in members)),
                                locations, 1.0, action, f"{len(members)} identical files"))
    return findings, group_of


def _explained(keys: Sequence[str], group_of: dict[str, int], near_pairs: set[frozenset[str]]) -> bool:
    """True when every pair of files is already one exact group or a near-duplicate pair."""
    for a, b in combinations(keys, 2):
        same_group = a in group_of and group_of[a] == group_of.get(b)
        if not same_group and frozenset((a, b)) not in near_pairs:
            return False
    return True


_HEADING = re.compile(r"^(#{1,6})\s+\S")
_FENCE = re.compile(r"^\s*(```|~~~)")


def markdown_sections(text: str) -> Iterator[tuple[int, int, str, str]]:
    """(first line, last line, heading, body with whitespace collapsed) for each heading section."""
    lines = text.split("\n")
    starts: list[int] = []
    fenced = False
    for number, line in enumerate(lines):
        if _FENCE.match(line):
            fenced = not fenced
        elif not fenced and _HEADING.match(line):
            starts.append(number)
    for index, start in enumerate(starts):
        end = (starts[index + 1] if index + 1 < len(starts) else len(lines)) - 1
        while end > start and not lines[end].strip():
            end -= 1
        body = " ".join(" ".join(lines[start:end + 1]).split())
        yield start + 1, end + 1, lines[start].strip(), body


def _exact_sections(
    docs: Sequence[SourceFile], group_of: dict[str, int], near_pairs: set[frozenset[str]]
) -> list[Finding]:
    by_hash: dict[str, dict[str, tuple[SourceFile, int, int, str]]] = defaultdict(dict)
    for doc in docs:
        if PurePosixPath(doc.path).suffix.lower() not in {".md", ".mdx", ".markdown"}:
            continue
        for start, end, heading, body in markdown_sections(doc.text):
            if len(body) >= MIN_SECTION_CHARS:
                by_hash[hashlib.sha256(body.encode()).hexdigest()].setdefault(doc.key, (doc, start, end, heading))
    findings: list[Finding] = []
    for members in by_hash.values():
        keys = sorted(members)
        if len(keys) < 2 or _explained(keys, group_of, near_pairs):
            continue
        heading = members[keys[0]][3]
        locations = tuple(Location(members[k][0].repo, members[k][0].path, members[k][1], members[k][2]) for k in keys)
        findings.append(Finding(
            "overlap", "exact_section", fingerprint("exact_section", heading, *keys), locations, 1.0,
            "Keep the section in one document and link to it from the others.",
            f"identical section {heading[:60]!r} in {len(keys)} files",
        ))
    return findings


# ---------------------------------------------------------------- winnowing

_CODE_TOKEN = re.compile(
    r"\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`|[A-Za-z_$][\w$]*|\d[\w.]*|[^\s\w]"
)
_COMMENT_LINE = ("#", "//", "/*", "*", "<!--", "--")
_WORD = re.compile(r"\w+")
_MOD = (1 << 61) - 1
_BASE = 1_000_003


@lru_cache(maxsize=None)
def _token_value(token: str) -> int:
    return int.from_bytes(hashlib.blake2b(token.encode(), digest_size=7).digest(), "big")


def code_tokens(text: str) -> list[tuple[str, int]]:
    """(token, line) pairs; strings become S, numbers N, and comment-only lines are dropped."""
    tokens: list[tuple[str, int]] = []
    for number, line in enumerate(text.split("\n"), start=1):
        if line.lstrip().startswith(_COMMENT_LINE):
            continue
        for token in _CODE_TOKEN.findall(line):
            if token[0] in "\"'`":
                token = "S"
            elif token[0].isdigit():
                token = "N"
            tokens.append((token, number))
    return tokens


def doc_tokens(text: str) -> list[tuple[str, int]]:
    return [(word.lower(), number) for number, line in enumerate(text.split("\n"), start=1)
            for word in _WORD.findall(line)]


def winnow(tokens: Sequence[tuple[str, int]], k: int, window: int) -> list[tuple[int, int]]:
    """Selected (hash, line) fingerprints: the rightmost smallest k-gram hash in each window."""
    if len(tokens) < k:
        return []
    values = [_token_value(token) for token, _ in tokens]
    top = pow(_BASE, k - 1, _MOD)
    rolling = 0
    for value in values[:k]:
        rolling = (rolling * _BASE + value) % _MOD
    hashes = [rolling]
    for i in range(k, len(values)):
        rolling = ((rolling - values[i - k] * top) * _BASE + values[i]) % _MOD
        hashes.append(rolling)
    selected: list[tuple[int, int]] = []
    candidates: deque[int] = deque()  # positions whose hashes increase from left to right
    last = -1
    for i, value in enumerate(hashes):
        while candidates and hashes[candidates[-1]] >= value:
            candidates.pop()
        candidates.append(i)
        if candidates[0] <= i - window:
            candidates.popleft()
        if i >= window - 1 and candidates[0] != last:
            last = candidates[0]
            selected.append((hashes[last], tokens[last][1]))
    if not selected:  # fewer k-grams than one window
        best = min(range(len(hashes)), key=lambda i: (hashes[i], -i))
        selected.append((hashes[best], tokens[best][1]))
    return selected


@dataclass(frozen=True)
class CloneClass:
    """Files that share the same set of fingerprints: one copied block, however many copies."""

    files: tuple[SourceFile, ...]
    spans: tuple[tuple[int, int], ...]  # first and last line of the shared fingerprints, per file
    shared: int  # fingerprints in the block
    score: float  # shared / fingerprints of the smallest member

    def locations(self, with_lines: bool = True) -> tuple[Location, ...]:
        return tuple(Location(f.repo, f.path, *(span if with_lines else (None, None)))
                     for f, span in zip(self.files, self.spans))


def clone_classes(
    files: Sequence[SourceFile],
    tokenize: Callable[[str], list[tuple[str, int]]],
    k: int,
    window: int,
    min_shared: int,
) -> list[CloneClass]:
    """Group shared fingerprints by the exact set of files holding them.

    A block pasted into eight files is one class of eight, not 28 pairs.
    Classes need at least ``min_shared`` fingerprints; fingerprints in more than
    BOILERPLATE_FILES files are ignored.
    """
    where: dict[int, dict[int, int]] = defaultdict(dict)  # hash -> file index -> first line
    unique: list[int] = []
    for index, source in enumerate(files):
        prints = winnow(tokenize(source.text), k, window)
        for value, line in prints:
            where[value].setdefault(index, line)
        unique.append(len({value for value, _ in prints}))
    blocks: dict[tuple[int, ...], list[dict[int, int]]] = defaultdict(list)
    for spots in where.values():
        if 2 <= len(spots) <= BOILERPLATE_FILES:
            blocks[tuple(sorted(spots))].append(spots)
    return [
        CloneClass(
            files=tuple(files[m] for m in members),
            spans=tuple((min(s[m] for s in prints), max(s[m] for s in prints)) for m in members),
            shared=len(prints),
            score=min(1.0, len(prints) / max(1, min(unique[m] for m in members))),
        )
        for members, prints in sorted(blocks.items())
        if len(prints) >= min_shared
    ]


def _one_exact_group(members: Sequence[SourceFile], group_of: dict[str, int]) -> bool:
    groups = {group_of.get(member.key) for member in members}
    return len(groups) == 1 and None not in groups


def _token_clones(code: Sequence[SourceFile], group_of: dict[str, int]) -> list[Finding]:
    findings: list[Finding] = []
    for block in clone_classes(code, code_tokens, CODE_K, CODE_WINDOW, CODE_MIN_SHARED):
        if _one_exact_group(block.files, group_of):
            continue
        locations = block.locations()
        action = ("Move the shared code into one package, or accept the copy."
                  if _spans_repos(locations) else "Extract the shared code into one function or module.")
        findings.append(Finding(
            "overlap", "token_clone", fingerprint("token_clone", *(f.key for f in block.files)), locations,
            round(block.score, 3), action,
            f"a block of {block.shared} code fingerprints in {len(block.files)} files, "
            f"{block.score:.0%} of the smallest",
        ))
    return findings


def _near_duplicates(docs: Sequence[SourceFile], group_of: dict[str, int]) -> list[Finding]:
    findings: list[Finding] = []
    for block in clone_classes(docs, doc_tokens, DOC_K, DOC_WINDOW, DOC_MIN_SHARED):
        if block.score < NEAR_DUPLICATE_SCORE or _one_exact_group(block.files, group_of):
            continue
        findings.append(Finding(
            "overlap", "near_duplicate", fingerprint("near_duplicate", *(f.key for f in block.files)),
            block.locations(with_lines=False), round(block.score, 3),
            "Merge into one document or link the copies to one source; check which copy is current.",
            f"{len(block.files)} documents share {block.score:.0%} of the smallest",
        ))
    return findings


# --------------------------------------------------------------------- gaps


def _at_root(paths: Sequence[str], *names: str) -> bool:
    wanted = {name.lower() for name in names}
    return any("/" not in path and path.lower() in wanted for path in paths)


def _root_prefix(paths: Sequence[str], *prefixes: str) -> bool:
    return any("/" not in path and path.lower().startswith(prefixes) for path in paths)


_TEST_FILE = re.compile(r"^test_.+\.py$|_test\.(py|go)$|\.(test|spec)\.[cm]?[jt]sx?$", re.IGNORECASE)
_TEST_DIRS = frozenset({"tests", "test", "__tests__", "spec"})


def _has_tests(paths: Sequence[str]) -> bool:
    return any(_TEST_DIRS.intersection(PurePosixPath(p).parts[:-1]) or _TEST_FILE.search(PurePosixPath(p).name)
               for p in paths)


def _hook_runs_graphify(listing: RepoListing) -> bool | None:
    try:
        done = subprocess.run(
            ["git", "-C", str(listing.root), "rev-parse", "--git-path", "hooks/post-commit"],
            capture_output=True, text=True, timeout=GIT_TIMEOUT_S, check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    hook = Path(done.stdout.strip())
    hook = hook if hook.is_absolute() else listing.root / hook
    try:
        return "graphify" in hook.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False


def _listed(test: Callable[[Sequence[str]], bool]) -> Callable[[RepoListing, dict], bool | None]:
    """A check over the tracked paths; unknown when git could not list them."""
    return lambda listing, _problems: None if listing.paths is None else test(listing.paths)


CHECKS: dict[str, Check] = {check.name: check for check in (
    Check("graph_current", "the graph is built from the current commit and indexed since",
          "Rebuild the graph (graphify update .) and refresh the index.",
          lambda listing, problems: not problems.get(listing.name)),
    Check("readme", "a README at the repository root", "Add a README that says what the repository is for.",
          _listed(lambda paths: _root_prefix(paths, "readme"))),
    Check("agent_instructions", "AGENTS.md or CLAUDE.md at the repository root",
          "Add agent instructions (AGENTS.md, with CLAUDE.md pointing to it).",
          _listed(lambda paths: _at_root(paths, "AGENTS.md", "CLAUDE.md"))),
    Check("tests", "tracked test files", "Add tests, or skip this check for the repository in the manifest.",
          _listed(_has_tests)),
    Check("graph_not_committed", "graphify-out/ is not committed",
          "Untrack graphify-out/ and add it to .gitignore, or skip this check in the manifest.",
          _listed(lambda paths: not any(p.startswith("graphify-out/") for p in paths))),
    Check("graph_hook", "the post-commit hook rebuilds the graph", "Run graphify hook install.",
          lambda listing, _problems: _hook_runs_graphify(listing), default=False),  # hooks are optional by policy
    Check("ci", "a GitHub Actions workflow", "Add a workflow that runs the tests.",
          _listed(lambda paths: any(p.startswith(".github/workflows/") for p in paths)), default=False),
    Check("license", "a LICENSE file at the repository root", "Add a license file.",
          _listed(lambda paths: _root_prefix(paths, "license", "licence", "copying")), default=False),
)}


def default_manifest() -> Manifest:
    return Manifest(tuple(name for name, check in CHECKS.items() if check.default))


def load_manifest(path: Path) -> Manifest:
    """Read the manifest, or use the default checks when there is none.

    Shape: ``{"checks": [...], "repos": {"NAME": {"skip": [...], "add": [...]}}}``.
    Every key is optional. Unknown check names are an error, so a typo cannot
    silently turn a check off.
    """
    if not path.is_file():
        return default_manifest()
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path.name}: expected a JSON object")
    checks = tuple(_check_names(data.get("checks", list(default_manifest().checks)), "checks"))
    repos = data.get("repos", {})
    if not isinstance(repos, dict):
        raise ValueError(f"{path.name}: repos must be an object of repository names")
    skip = {name: frozenset(_check_names(rules.get("skip", []), f"{name}.skip")) for name, rules in repos.items()}
    add = {name: frozenset(_check_names(rules.get("add", []), f"{name}.add")) for name, rules in repos.items()}
    return Manifest(checks, skip, add)


def _check_names(values: object, where: str) -> list[str]:
    if not isinstance(values, list) or not all(isinstance(value, str) for value in values):
        raise ValueError(f"manifest {where}: expected a list of check names")
    unknown = sorted(set(values) - set(CHECKS))
    if unknown:
        raise ValueError(f"manifest {where}: unknown checks {unknown}; known: {sorted(CHECKS)}")
    return values


def run_checks(
    listings: Sequence[RepoListing], manifest: Manifest, problems: dict[str, tuple[str, ...]]
) -> dict[tuple[str, str], CheckStatus]:
    statuses: dict[tuple[str, str], CheckStatus] = {}
    for listing in listings:
        for name, check in CHECKS.items():
            if not listing.git or not manifest.applies(listing.name, name):
                statuses[(listing.name, name)] = "skip"
                continue
            passed = check.test(listing, problems)
            statuses[(listing.name, name)] = "unknown" if passed is None else ("pass" if passed else "fail")
    return statuses


def gap_findings(statuses: dict[tuple[str, str], CheckStatus]) -> list[Finding]:
    return [
        Finding("gap", f"check:{check}", f"gap:{repo}:{check}", (Location(repo),), 1.0, CHECKS[check].action,
                f"expected {CHECKS[check].expectation}")
        for (repo, check), status in sorted(statuses.items())
        if status == "fail"
    ]


# ------------------------------------------------------------------ storage


def write_findings(conn: sqlite3.Connection, result: ScanResult) -> None:
    """Replace this scan's findings, check results and scan record in one transaction.

    Folder copies and document overlaps (``OTHER_SCANS``) come from their own scans and are kept.
    """
    meta = {
        "scanned_at": result.scanned_at,
        "files_read": str(result.files_read),
        "files_skipped": str(result.files_skipped),
        "unlisted": ",".join(result.unlisted),
        "semantic": result.semantic,
        "compared": json.dumps(dict(result.compared), ensure_ascii=False),
        "stopped": json.dumps(list(result.stopped), ensure_ascii=False),
    }
    conn.execute("BEGIN IMMEDIATE")
    try:
        kept = ", ".join("?" * len(OTHER_SCANS))
        conn.execute("DELETE FROM finding_locations WHERE finding_id IN "
                     f"(SELECT finding_id FROM findings WHERE method NOT IN ({kept}))", OTHER_SCANS)
        conn.execute(f"DELETE FROM findings WHERE method NOT IN ({kept})", OTHER_SCANS)
        for table in ("finding_checks", "findings_scan"):
            conn.execute(f"DELETE FROM {table}")
        seen: set[str] = set()
        for finding in result.findings:
            if finding.fingerprint not in seen:
                seen.add(finding.fingerprint)
                _insert_finding(conn, finding)
        conn.executemany("INSERT INTO finding_checks(repo, check_name, status) VALUES (?, ?, ?)",
                         [(repo, check, status) for (repo, check), status in sorted(result.checks.items())])
        conn.executemany("INSERT INTO findings_scan(key, value) VALUES (?, ?)", sorted(meta.items()))
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def _insert_finding(conn: sqlite3.Connection, finding: Finding) -> None:
    finding_id = conn.execute(
        "INSERT INTO findings(fingerprint, kind, method, score, action, detail) VALUES (?, ?, ?, ?, ?, ?) "
        "RETURNING finding_id",
        (finding.fingerprint, finding.kind, finding.method, finding.score, finding.action, finding.detail),
    ).fetchone()[0]
    conn.executemany(
        "INSERT INTO finding_locations(finding_id, position, repo, path, start_line, end_line) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        [(finding_id, position, loc.repo, loc.path, loc.start, loc.end)
         for position, loc in enumerate(finding.locations)],
    )


# ----------------------------------------------------------------- baseline


def manifest_path(index_file: Path) -> Path:
    return index_file.with_name("findings-manifest.json")


def baseline_path(index_file: Path) -> Path:
    return index_file.with_name("findings-baseline.json")


def record_baseline(conn: sqlite3.Connection, path: Path) -> int:
    """Record every stored finding as known. Returns how many were recorded."""
    fingerprints = sorted(row[0] for row in conn.execute("SELECT fingerprint FROM findings"))
    payload = {"recorded_at": datetime.now(tz=timezone.utc).isoformat(timespec="seconds"),
               "fingerprints": fingerprints}
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, indent=1)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    return len(fingerprints)


def load_baseline(path: Path) -> lq.Baseline | None:
    """The recorded baseline, or None when none has been recorded."""
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    return lq.Baseline(frozenset(data.get("fingerprints", [])), str(data.get("recorded_at", "")))
