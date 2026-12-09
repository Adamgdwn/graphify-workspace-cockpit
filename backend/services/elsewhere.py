"""Similar items in the folders not chosen (plan: "The map as a working tool", slice M4).

When a folder set is open, this light check compares the chosen folders' files
with the other folders on Scope: the top folders of the scope's root, minus the
chosen ones. A folder that holds a chosen folder is opened, and its other
folders are checked instead. Four signals, each cheap:

- same file: identical bytes (sizes first; only files of a matching size are hashed);
- same text: a paragraph of 200 or more characters found in both (Markdown and plain text);
- same headings: two or more Markdown headings of three or more words found in both;
- same name: a distinctive file name (two or more words) found in both.

A name, heading, paragraph or file found in many files on either side is a
template or boilerplate (a licence, "Getting started"): it is counted, not
listed. Each file elsewhere is listed once, with its strongest match. Matching
by meaning is not part of this check.

Read-only and local. A git project is listed by git (tracked files and new
files it does not ignore); any other folder by directory listing. Cloud-only,
hidden, system and linked entries are skipped from the listing without being
opened, likely secrets and the scope's ignored folders are never entered, and
nothing is written into any folder. Each folder's listing stops at
``MAX_FILES_PER_FOLDER`` files and says so.
"""

from __future__ import annotations

import fnmatch
import hashlib
import os
import re
import subprocess
import json
import time
from collections import defaultdict
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import findings as fs
from . import working_copies as wc

MAX_FILES_PER_FOLDER = 10_000  # files listed from one folder not chosen; the listing stops there
MAX_CHOSEN_FILES = 50_000  # files listed from one chosen folder
MAX_READ_BYTES = 1_000_000  # larger text files are compared by name and bytes only
MAX_HASH_BYTES = 200_000_000  # larger files are never hashed
MIN_SAME_FILE_BYTES = 200  # smaller identical files are too generic to report
MIN_PARAGRAPH_CHARS = 200
MIN_HEADING_WORDS = 3
MIN_SHARED_HEADINGS = 2  # one shared heading says little; two start to say the documents cover the same ground
COMMON_FOLDERS = 5  # in more of the other folders than this: common
COMMON_FILES = 10  # in more files elsewhere than this: common
COMMON_CHOSEN = 3  # in more of the chosen files than this: a template of the owner's own
MAX_MATCHES_PER_FOLDER = 100  # listed per folder; the rest are counted
GIT_TIMEOUT_S = 30
KEEP_FOR = timedelta(hours=1)  # a kept answer this young is shown as it is; an older one is checked again
RULES_VERSION = 1  # raise when the signals or limits change, so kept answers are checked again

TEXT_EXTENSIONS = fs.DOC_EXTENSIONS
MARKDOWN_EXTENSIONS = frozenset({".md", ".mdx", ".markdown"})
MEDIA_EXTENSIONS = frozenset({
    ".avif", ".bmp", ".gif", ".ico", ".jpeg", ".jpg", ".png", ".svg", ".webp", ".tif", ".tiff",
    ".mp3", ".mp4", ".mov", ".wav", ".webm", ".woff", ".woff2", ".ttf", ".otf", ".eot",
})
GENERIC_STEMS = frozenset({  # names many projects have; a match on one says nothing
    "readme", "license", "licence", "changelog", "contributing", "code_of_conduct", "security", "start_here",
    "ai_bootstrap", "package", "tsconfig", "requirements", "makefile", "dockerfile", "docker-compose",
    "eslint.config", "vite.config", "next.config", "tailwind.config", "postcss.config", "vitest.config",
    "jest.config", "playwright.config", "next-env.d", "vite-env.d", "global.d",
})
SIGNALS = ("same_file", "same_text", "same_heading", "same_name")  # strongest first

_FENCE = re.compile(r"^\s*(```|~~~)")
_HEADING = re.compile(r"^#{1,6}\s+(.+?)\s*#*\s*$")
_NUMBERING = re.compile(r"^(\d+[.)]?)+\s+")
_NOT_WORD = re.compile(r"[^\w\s]+")
_PARAGRAPH_BREAK = re.compile(r"\n\s*\n")
_NAME_WORD = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+")


class ScopeMissing(ValueError):
    """No folders are saved on Scope yet."""


# -------------------------------------------------------------------- folders


def _key(path: str) -> str:
    return os.path.normcase(os.path.normpath(path))


def _within(path: str, parent: str) -> bool:
    return _key(path).startswith(_key(parent).rstrip(os.sep) + os.sep)


def _suffix(name: str) -> str:
    return os.path.splitext(name)[1].lower()


@dataclass(frozen=True)
class Rules:
    """What a listing never enters or keeps: the findings scan's rules plus the scope's ignore patterns."""

    skip_dirs: frozenset[str]
    dir_paths: tuple[str, ...]  # patterns of more than one folder, such as workspace/state
    file_pattern: re.Pattern[str] | None
    excluded: frozenset[str]  # paths the owner excluded on Scope

    @classmethod
    def from_profile(cls, profile: Mapping) -> Rules:
        patterns = [str(p).strip().lower() for p in profile.get("exclude_patterns") or () if isinstance(p, str)]
        dirs = [p.strip("/") for p in patterns if p.endswith("/")]
        files = [fnmatch.translate(p) for p in patterns if p and not p.endswith("/")]
        return cls(
            frozenset(fs.SKIP_DIRS | {d for d in dirs if "/" not in d}),
            tuple(d for d in dirs if "/" in d),
            re.compile("|".join(files)) if files else None,
            frozenset(_key(str(p)) for p in profile.get("excluded_paths") or ()),
        )

    def skip_dir(self, name: str, rel: str, full: str) -> bool:
        lower = name.lower()
        if lower in self.skip_dirs or name.startswith(".") or fs._SECRET_NAME.search(name):
            return True
        if self.dir_paths and any(rel.lower() == d or rel.lower().endswith("/" + d) for d in self.dir_paths):
            return True
        return bool(self.excluded) and _key(full) in self.excluded

    def skip_file(self, name: str, full: str) -> bool:
        lower = name.lower()
        if lower in fs.SKIP_NAMES or name.startswith(".") or fs._SECRET_NAME.search(lower):
            return True
        if _suffix(lower) in MEDIA_EXTENSIONS or (self.file_pattern and self.file_pattern.match(lower)):
            return True
        return bool(self.excluded) and _key(full) in self.excluded


_SKIPPED_ATTRS = wc._HIDDEN | wc._SYSTEM | wc.CLOUD_ONLY


def _listing(path: str) -> list[os.DirEntry]:
    try:
        with os.scandir(path) as entries:
            return sorted(entries, key=lambda entry: entry.name)
    except OSError:
        return []


def _visible(entry: os.DirEntry) -> bool:
    """Not hidden, system, cloud-only or a link; from the listing alone, so nothing is opened."""
    if wc._link(entry):
        return False
    try:
        return not wc.stat_attrs(entry.stat(follow_symlinks=False)) & _SKIPPED_ATTRS
    except OSError:
        return False


def folders_not_chosen(root: Path, chosen: Sequence[Path], rules: Rules) -> list[Path]:
    """The root's folders minus the chosen ones; a folder holding a chosen folder is opened instead."""
    found: list[Path] = []
    for entry in _listing(str(root)):
        if (not entry.is_dir(follow_symlinks=False) or not _visible(entry)
                or rules.skip_dir(entry.name, entry.name, entry.path)):
            continue
        if any(_key(entry.path) == _key(str(c)) for c in chosen):
            continue
        if any(_within(str(c), entry.path) for c in chosen):
            found.extend(folders_not_chosen(Path(entry.path), chosen, rules))
        else:
            found.append(Path(entry.path))
    return found


@dataclass(frozen=True)
class Walked:
    files: list[tuple[str, int]]  # (path inside the folder, size)
    stopped: bool  # the listing reached its limit


def _git_files(folder: str) -> list[str] | None:
    """A git project's tracked files and the new files it does not ignore; None when git cannot say."""
    try:
        done = subprocess.run(
            ["git", "-C", folder, "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            capture_output=True, timeout=GIT_TIMEOUT_S, check=True, env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"},
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return sorted({part.decode("utf-8", "replace") for part in done.stdout.split(b"\0") if part})


def _kept_git_path(rel: str, rules: Rules, base: str) -> bool:
    parts = rel.split("/")
    for depth, part in enumerate(parts[:-1]):
        if rules.skip_dir(part, "/".join(parts[:depth + 1]), ""):
            return False
    return not rules.skip_file(parts[-1], os.path.join(base, *parts))


def _git_listed(path: str, rel: str, tracked: Sequence[str], rules: Rules) -> Iterator[tuple[str, int]]:
    """The git project's files that are kept, on this computer and plain files, with their sizes."""
    for inner in tracked:
        if not _kept_git_path(inner, rules, path):
            continue
        try:
            stat = os.lstat(os.path.join(path, inner))
        except OSError:
            continue
        if stat.st_mode & 0o170000 == 0o100000 and not wc.stat_attrs(stat) & _SKIPPED_ATTRS:
            yield (f"{rel}/{inner}" if rel else inner), stat.st_size  # not a link, submodule or cloud-only file


def walk(folder: Path, rules: Rules, limit: int) -> Walked:
    """Every file worth comparing, up to ``limit``; git projects inside are listed by git."""
    files: list[tuple[str, int]] = []
    stack: list[tuple[str, str]] = [(str(folder), "")]
    while stack:
        path, rel = stack.pop()
        tracked = _git_files(path) if os.path.exists(os.path.join(path, ".git")) else None
        if tracked is not None:
            for listed in _git_listed(path, rel, tracked, rules):
                if len(files) >= limit:
                    return Walked(files, True)
                files.append(listed)
            continue
        for entry in _listing(path):
            if not _visible(entry):
                continue
            child = f"{rel}/{entry.name}" if rel else entry.name
            if entry.is_dir(follow_symlinks=False):
                if not rules.skip_dir(entry.name, child, entry.path):
                    stack.append((entry.path, child))
            elif entry.is_file(follow_symlinks=False) and not rules.skip_file(entry.name, entry.path):
                if len(files) >= limit:
                    return Walked(files, True)
                files.append((child, entry.stat(follow_symlinks=False).st_size))
    return Walked(files, False)


# ---------------------------------------------------------------- text keys


def _read(path: str) -> str | None:
    try:
        with open(path, "rb") as handle:
            raw = handle.read()
    except OSError:
        return None
    if b"\0" in raw[:8192]:
        return None
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def heading_key(text: str) -> str | None:
    """A heading compared without numbering, punctuation or case; None when too short to mean anything."""
    words = _NOT_WORD.sub(" ", _NUMBERING.sub("", text.strip())).casefold().split()
    return " ".join(words) if len(words) >= MIN_HEADING_WORDS else None


def headings(text: str) -> dict[str, str]:
    """Markdown headings outside code fences: compared key to the heading as written."""
    found: dict[str, str] = {}
    fenced = False
    for line in text.splitlines():
        if not line or line[0] not in "#`~ \t":
            continue
        if _FENCE.match(line):
            fenced = not fenced
        elif not fenced and (match := _HEADING.match(line)):
            key = heading_key(match.group(1))
            if key:
                found.setdefault(key, match.group(1).strip())
    return found


def paragraph_keys(text: str) -> set[bytes]:
    """Fingerprints of the long paragraphs, compared without spacing or case."""
    keys = set()
    for block in _PARAGRAPH_BREAK.split(text.replace("\r\n", "\n")):
        if len(block) < MIN_PARAGRAPH_CHARS:
            continue
        normal = " ".join(block.split()).casefold()
        if len(normal) >= MIN_PARAGRAPH_CHARS:
            keys.add(hashlib.blake2b(normal.encode("utf-8"), digest_size=12).digest())
    return keys


def file_hash(path: str) -> bytes | None:
    digest = hashlib.blake2b(digest_size=16)
    try:
        with open(path, "rb") as handle:
            while chunk := handle.read(1 << 20):
                digest.update(chunk)
    except OSError:
        return None
    return digest.digest()


def distinctive_name(name: str) -> bool:
    """Two or more words, not a name every project has: ``proposal-pricing.md``, not ``build.mjs``."""
    stem = os.path.splitext(name)[0].lstrip(".")
    return stem.lower() not in GENERIC_STEMS and len(_NAME_WORD.findall(stem)) >= 2 and len(stem) >= 6


# ------------------------------------------------------------------- compare


@dataclass
class _Chosen:
    """The chosen folders' files, keyed for each signal."""

    labels: list[str] = field(default_factory=list)  # each chosen file, relative to the scope's root
    paths: list[str] = field(default_factory=list)
    by_size: dict[int, list[int]] = field(default_factory=lambda: defaultdict(list))
    by_name: dict[str, list[int]] = field(default_factory=lambda: defaultdict(list))
    by_heading: dict[str, list[int]] = field(default_factory=lambda: defaultdict(list))
    by_paragraph: dict[bytes, list[int]] = field(default_factory=lambda: defaultdict(list))
    heading_text: dict[str, str] = field(default_factory=dict)
    hashes: dict[int, bytes | None] = field(default_factory=dict)

    def add(self, label: str, path: str, size: int) -> None:
        number = len(self.labels)
        self.labels.append(label)
        self.paths.append(path)
        name = label.rsplit("/", 1)[-1]
        if size >= MIN_SAME_FILE_BYTES:
            self.by_size[size].append(number)
        if distinctive_name(name):
            self.by_name[name.lower()].append(number)
        suffix = _suffix(name)
        if suffix in TEXT_EXTENSIONS and size <= MAX_READ_BYTES and (text := _read(path)) is not None:
            for key in paragraph_keys(text):
                self.by_paragraph[key].append(number)
            if suffix in MARKDOWN_EXTENSIONS:
                for key, written in headings(text).items():
                    self.by_heading[key].append(number)
                    self.heading_text.setdefault(key, written)

    def hash_of(self, number: int) -> bytes | None:
        if number not in self.hashes:
            self.hashes[number] = file_hash(self.paths[number])
        return self.hashes[number]

    def chosen_count(self, signal: str, key: object) -> int:
        table = {"same_name": self.by_name, "same_heading": self.by_heading, "same_text": self.by_paragraph}.get(signal)
        if table is None:
            return sum(1 for number, digest in self.hashes.items() if digest == key)
        return len(table.get(key, ()))  # type: ignore[call-overload]


@dataclass
class _Seen:
    """Where each key turned up elsewhere: which folders, and how many files."""

    folders: dict[tuple[str, object], set[int]] = field(default_factory=lambda: defaultdict(set))
    files: dict[tuple[str, object], int] = field(default_factory=lambda: defaultdict(int))

    def add(self, signal: str, key: object, folder: int) -> None:
        self.folders[(signal, key)].add(folder)
        self.files[(signal, key)] += 1

    def common(self, signal: str, key: object, chosen: _Chosen) -> bool:
        return (len(self.folders[(signal, key)]) > COMMON_FOLDERS or self.files[(signal, key)] > COMMON_FILES
                or chosen.chosen_count(signal, key) > COMMON_CHOSEN)


# (chosen file, other folder, path in that folder) -> signal -> the keys that matched
_Hits = dict[tuple[int, int, str], dict[str, list[object]]]


_Found = dict[tuple[int, str], list[object]]  # (chosen file, signal) -> the keys that matched


def _note(found: _Found, seen: _Seen, folder: int, signal: str, key: object, numbers: Sequence[int]) -> None:
    if numbers:
        seen.add(signal, key, folder)
    for number in numbers:
        found[(number, signal)].append(key)


def _text_signals(chosen: _Chosen, folder: int, text: str, markdown: bool, found: _Found, seen: _Seen) -> None:
    for key in paragraph_keys(text) & chosen.by_paragraph.keys():
        _note(found, seen, folder, "same_text", key, chosen.by_paragraph[key])
    if markdown:
        for key in headings(text).keys() & chosen.by_heading.keys():
            _note(found, seen, folder, "same_heading", key, chosen.by_heading[key])


def _compare_folder(chosen: _Chosen, folder: int, base: Path, files: Sequence[tuple[str, int]],
                    hits: _Hits, seen: _Seen) -> None:
    """Every signal between one folder not chosen and the chosen files."""
    for rel, size in files:
        lower = rel.rsplit("/", 1)[-1].lower()
        path = os.path.join(base, rel)
        found: _Found = defaultdict(list)
        _note(found, seen, folder, "same_name", lower, chosen.by_name.get(lower, ()))
        if size in chosen.by_size and size <= MAX_HASH_BYTES and (digest := file_hash(path)) is not None:
            _note(found, seen, folder, "same_file", digest,
                  [n for n in chosen.by_size[size] if chosen.hash_of(n) == digest])
        suffix = _suffix(lower)
        if suffix in TEXT_EXTENSIONS and size <= MAX_READ_BYTES and (text := _read(path)) is not None:
            _text_signals(chosen, folder, text, suffix in MARKDOWN_EXTENSIONS, found, seen)
        for (number, signal), keys in found.items():
            hits.setdefault((number, folder, rel), {})[signal] = keys


def _uncommon(signals: Mapping[str, list[object]], seen: _Seen, chosen: _Chosen) -> dict[str, list[object]]:
    kept = {}
    for signal in SIGNALS:
        keys = [k for k in signals.get(signal, ()) if not seen.common(signal, k, chosen)]
        if signal == "same_heading" and len(keys) < MIN_SHARED_HEADINGS:
            continue
        if keys:
            kept[signal] = keys
    return kept


def _describe(signal: str, keys: Sequence[object], chosen: _Chosen) -> str:
    if signal == "same_text":
        return f"{len(keys)} paragraph{'s' if len(keys) != 1 else ''} in common"
    if signal == "same_heading":
        shown = ", ".join(f"\"{chosen.heading_text[k]}\"" for k in keys[:2])  # type: ignore[index]
        return f"{len(keys)} headings in common: {shown}" + (" …" if len(keys) > 2 else "")
    if signal == "same_name":
        return "same file name"
    return "identical file"


def _rank(kept: Mapping[str, list[object]]) -> tuple[int, int]:
    best = next(s for s in SIGNALS if s in kept)
    return SIGNALS.index(best), -len(kept[best])


def _list_chosen(root: Path, chosen_folders: Sequence[Path], rules: Rules) -> tuple[_Chosen, list[str]]:
    """The chosen folders' files keyed for comparing, and the chosen folders listed only in part."""
    chosen = _Chosen()
    stopped = []
    for folder in chosen_folders:
        walked = walk(folder, rules, MAX_CHOSEN_FILES)
        label = _relative(folder, root)
        if walked.stopped:
            stopped.append(label)
        for rel, size in walked.files:
            chosen.add(f"{label}/{rel}" if label else rel, os.path.join(folder, rel), size)
    return chosen, stopped


_Best = dict[tuple[int, str], tuple[tuple[int, int], int, dict[str, list[object]]]]


def _best_per_file(hits: _Hits, seen: _Seen, chosen: _Chosen) -> tuple[_Best, dict[tuple[int, str], int], int]:
    """One row per file elsewhere: its strongest uncommon match, how many chosen files it matched, and how
    many files elsewhere matched only on common or weak signals."""
    best: _Best = {}
    matched_by: dict[tuple[int, str], int] = defaultdict(int)
    weak = set()
    for (number, folder, rel), signals in hits.items():
        kept = _uncommon(signals, seen, chosen)
        if not kept:
            weak.add((folder, rel))
            continue
        if "same_file" in kept:  # identical bytes say it all
            kept = {"same_file": kept["same_file"]}
        matched_by[(folder, rel)] += 1
        rank = _rank(kept)
        current = best.get((folder, rel))
        if current is None or (rank, chosen.labels[number]) < (current[0], chosen.labels[current[1]]):
            best[(folder, rel)] = (rank, number, kept)
    return best, matched_by, len(weak - set(best))


def _folder_rows(best: _Best, matched_by: Mapping[tuple[int, str], int], chosen: _Chosen, others: Sequence[Path],
                 root: Path, stopped: Sequence[str]) -> list[dict]:
    """Each folder with matches, strongest first, with its matches strongest first."""
    by_folder: dict[int, list[tuple[tuple[int, int], dict]]] = defaultdict(list)
    for (folder, rel), (rank, number, kept) in best.items():
        how = list(kept)
        by_folder[folder].append((rank, {
            "there": rel,
            "here": chosen.labels[number],
            "also": matched_by[(folder, rel)] - 1,
            "how": how,
            "detail": _describe(how[0], kept[how[0]], chosen),
        }))
    rows = []
    for folder, ranked in by_folder.items():
        matches = [m for _, m in sorted(ranked, key=lambda r: (r[0], r[1]["there"].casefold()))]
        counts = {s: sum(1 for m in matches if m["how"][0] == s) for s in SIGNALS}
        name = _relative(others[folder], root)
        rows.append({
            "folder": name,
            "path": str(others[folder]),
            "items": len(matches),
            "counts": {s: n for s, n in counts.items() if n},
            "matches": matches[:MAX_MATCHES_PER_FOLDER],
            "more": max(0, len(matches) - MAX_MATCHES_PER_FOLDER),
            "stopped": name in stopped,
        })
    rows.sort(key=lambda f: (-(f["counts"].get("same_file", 0) + f["counts"].get("same_text", 0)), -f["items"],
                             f["folder"].casefold()))
    return rows


def check(profile: Mapping, *, now: Callable[[], float] = time.perf_counter) -> dict:
    """The light check for a saved scope, as the map and the agent command show it."""
    started = now()
    root = Path(str(profile.get("root") or ""))
    chosen_folders = [Path(str(p)) for p in profile.get("included_paths") or ()]
    if not root.is_dir() or not chosen_folders:
        raise ScopeMissing("No workspace folders are saved yet. Choose them on Scope first.")
    rules = Rules.from_profile(profile)
    chosen, chosen_stopped = _list_chosen(root, chosen_folders, rules)

    others = folders_not_chosen(root, chosen_folders, rules)
    hits: _Hits = {}
    seen = _Seen()
    stopped: list[str] = []
    compared = 0
    for number, folder in enumerate(others):
        walked = walk(folder, rules, MAX_FILES_PER_FOLDER)
        compared += len(walked.files)
        if walked.stopped:
            stopped.append(_relative(folder, root))
        _compare_folder(chosen, number, folder, walked.files, hits, seen)

    best, matched_by, weak = _best_per_file(hits, seen, chosen)
    folders = _folder_rows(best, matched_by, chosen, others, root, stopped)
    return {
        "root": str(root),
        "chosen": [_relative(f, root) for f in chosen_folders],
        "checked": len(others),
        "chosen_files": len(chosen.labels),
        "files_compared": compared,
        "items": sum(f["items"] for f in folders),
        "folders": folders,
        "common": weak,
        "stopped": stopped,
        "chosen_stopped": chosen_stopped,
        "limit": MAX_FILES_PER_FOLDER,
        "seconds": round(now() - started, 1),
    }


def _relative(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


SIGNAL_WORDS = {"same_file": "identical", "same_text": "shared text", "same_heading": "shared headings",
                "same_name": "same name"}


def lines(result: Mapping) -> Iterator[str]:
    """The answer in a few lines for an agent: each folder, then each file there with its closest match here."""
    chosen = ", ".join(result.get("chosen") or ()) or "the chosen folders"
    folders = result.get("folders") or []
    yield (f"{result.get('items', 0)} similar items in {len(folders)} of the {result.get('checked', 0)} folders not "
           f"chosen (compared with {chosen}; {result.get('files_compared', 0)} files listed in "
           f"{result.get('seconds')} s)")
    for folder in folders:
        counts = ", ".join(f"{n} {SIGNAL_WORDS[s]}" for s, n in folder["counts"].items())
        yield f"{folder['folder']}: {folder['items']} items ({counts})"
        for match in folder["matches"]:
            also = f" (and {match['also']} more here)" if match["also"] else ""
            yield f"  {folder['folder']}/{match['there']}  ~  {match['here']}{also}  {match['detail']}"
        if folder["more"]:
            yield f"  ... {folder['more']} more"
    if result.get("common"):
        yield f"{result['common']} files elsewhere match only on common names, headings or text, or on a single heading; not listed"
    if result.get("stopped"):
        yield (f"listing stopped after {result.get('limit')} files in: {', '.join(result['stopped'])}; files past "
               f"that point were not compared")
    if result.get("chosen_stopped"):
        yield f"chosen folders listed only in part: {', '.join(result['chosen_stopped'])}"
    yield f"paths are relative to {result.get('root')}"
    if result.get("checked_at"):
        yield f"checked {result['checked_at']}; kept for an hour (--refresh checks again)"


def saved_check(
    profile: Mapping,
    cache_file: Path,
    write_json_atomic: Callable[[Path, object], None],
    *,
    refresh: bool = False,
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    compute: Callable[[Mapping], dict] = check,
) -> dict:
    """The check for ``profile``, kept in ``cache_file`` for ``KEEP_FOR`` so opening the map again is instant.

    The answer carries ``checked_at``. A change of folders, of ``RULES_VERSION`` or ``refresh`` checks again.
    """
    current = now()
    if not refresh:
        try:
            kept = json.loads(cache_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            kept = None
        if (isinstance(kept, dict) and kept.get("rules") == RULES_VERSION and kept.get("profile") == profile
                and isinstance(kept.get("result"), dict)):
            try:
                checked = datetime.fromisoformat(str(kept["result"].get("checked_at")))
            except ValueError:
                checked = None
            if checked is not None and timedelta(0) <= current - checked < KEEP_FOR:
                return kept["result"]
    result = {**compute(profile), "checked_at": current.isoformat(timespec="seconds")}
    write_json_atomic(cache_file, {"rules": RULES_VERSION, "profile": dict(profile), "result": result})
    return result
