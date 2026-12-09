"""Business documents by name (Chunk 12, slice 12a).

``documents scan`` lists every ``metadata`` root in ``working-copy-roots.json``
(the owner's OneDrive and business folders): each file's path, name, type,
size, modified time and whether it is cloud-only. The listing goes to
``business-documents.sqlite3`` beside the lookup index, with a full-text table
over the name and folder words, and ``search`` with kind ``business`` answers
from it.

The walk keeps the Chunk 11 read-only rules: it lists folders and opens no
file, so nothing is downloaded and nothing under the root changes. It skips
dot, hidden and system entries, links, excluded and generated folders, git
folders (code, not documents), Office lock files and secret-looking names.
Document text is read separately (``document_text.py``, slice M2); ``search``
adds its text matches, with a snippet, after the name matches.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import time
from collections.abc import Callable, Iterable, Sequence
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from . import findings as fs
from . import lookup_query as lq
from . import working_copies as wc

KIND = "business"
NOT_SCANNED = "no business document listing yet; build it with: python -m backend.lookup documents scan"
FETCH_CAP = 200  # most matches ranked

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    doc_id INTEGER PRIMARY KEY,
    root TEXT NOT NULL,
    path TEXT NOT NULL,
    size INTEGER NOT NULL,
    mtime_ns INTEGER NOT NULL,
    cloud_only INTEGER NOT NULL,
    UNIQUE (root, path)
);
CREATE VIRTUAL TABLE IF NOT EXISTS document_fts USING fts5(name, folder, tokenize = 'porter unicode61');
CREATE TABLE IF NOT EXISTS listed_roots (
    root TEXT PRIMARY KEY,
    documents INTEGER NOT NULL,
    scanned_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS listed_folders (
    root TEXT NOT NULL, path TEXT NOT NULL, PRIMARY KEY(root, path)
);
CREATE TABLE IF NOT EXISTS comparison_roots (
    root TEXT PRIMARY KEY, scope_key TEXT NOT NULL, previous_scan TEXT
);
CREATE TABLE IF NOT EXISTS scan_changes (
    root TEXT NOT NULL, path TEXT NOT NULL, kind TEXT NOT NULL, change TEXT NOT NULL,
    PRIMARY KEY(root, path, kind)
);
"""


def listing_path(index_file: Path) -> Path:
    return index_file.with_name("business-documents.sqlite3")


# --------------------------------------------------------------- the walk


@dataclass(frozen=True)
class Document:
    root: str  # the root's label
    path: str  # relative to the root, "/" separated
    size: int
    mtime_ns: int
    cloud_only: bool

    @property
    def handle(self) -> str:
        return f"{self.root}:{self.path}"

    @property
    def name(self) -> str:
        return PurePosixPath(self.path).name

    @property
    def folder(self) -> str:
        parent = str(PurePosixPath(self.path).parent)
        return "" if parent == "." else parent


@dataclass
class DocumentCounts(wc.WalkCounts):
    git_folders_skipped: int = 0
    hidden_skipped: int = 0  # dot, hidden or system files and Office lock files


@dataclass(frozen=True)
class DocumentScan:
    roots: tuple[str, ...]
    documents: tuple[Document, ...]
    counts: DocumentCounts
    seconds: float
    scanned_at: str
    folders: dict[str, set[str]]
    scope_keys: dict[str, str]


class ScanConfigurationError(ValueError):
    """The document roots or output location need configuration."""


def refresh_listing(index_file: Path, *, verify: bool, report: Callable[[str], None]) -> DocumentScan:
    """Scan only the configured roots and publish once verification succeeds."""
    roots_file = wc.roots_path(index_file)
    try:
        roots = wc.load_roots(roots_file)
    except (OSError, ValueError) as error:
        raise ScanConfigurationError(f"{roots_file.name}: {error}") from error
    metadata = [root for root in roots if root.mode == "metadata"]
    if not metadata:
        raise ValueError(f"{roots_file.name} lists no metadata root. Configure a document folder before scanning.")
    output = listing_path(index_file)
    if protected := wc.protected_output_root(metadata, output):
        raise ScanConfigurationError(f"Scan state must be stored outside metadata root {protected.label}.")
    before = {root.label: wc.metadata_snapshot(root.path) for root in metadata} if verify else {}
    result = scan(roots)
    counts = result.counts
    report(f"listed {len(result.documents)} business documents in {', '.join(result.roots)} in {result.seconds} s: "
           f"walked {counts.folders} folders ({counts.unreadable} unreadable, {counts.git_folders_skipped} git "
           f"folders skipped); {counts.cloud_only_files} cloud-only, never opened; {counts.secret_names_skipped} "
           f"secret-like names and {counts.hidden_skipped} hidden or lock files skipped")
    if verify and (problem := wc.verification_problem(metadata, before, report)):
        raise ValueError(f"Document scan discarded after verification failed. {problem}")
    with closing(connect_listing(output)) as conn:
        write_listing(conn, result)
    return result


def scan(roots: Sequence[wc.Root]) -> DocumentScan:
    """List the documents in every metadata root, opening no file."""
    started = time.perf_counter()
    scanned_at = datetime.now(tz=timezone.utc).isoformat(timespec="microseconds")
    counts = DocumentCounts()
    metadata = [root for root in roots if root.mode == "metadata"]
    documents: list[Document] = []
    folders: dict[str, set[str]] = {}
    scopes: dict[str, str] = {}
    for root in metadata:
        nested = [other.path for other in roots if other != root and other.path.is_relative_to(root.path)]
        folders[root.label] = set()
        documents += list_root(root, nested, counts, folders[root.label])
        scope = [os.path.normcase(str(root.path)), sorted(root.exclude), sorted(os.path.normcase(str(p)) for p in nested)]
        scopes[root.label] = hashlib.sha256(json.dumps(scope).encode()).hexdigest()
    return DocumentScan(tuple(root.label for root in metadata), tuple(documents), counts,
                        round(time.perf_counter() - started, 2),
                        scanned_at, folders, scopes)


def list_root(root: wc.Root, other_roots: Iterable[Path], counts: DocumentCounts, folders: set[str]) -> list[Document]:
    others = {os.path.normcase(str(path)) for path in other_roots}
    found: list[Document] = []
    stack: list[tuple[Path, str]] = [(root.path, "")]
    while stack:
        path, rel = stack.pop()
        counts.folders += 1
        entries = wc._scandir(path, counts)
        if any(entry.name.lower() == ".git" for entry in entries):
            counts.git_folders_skipped += 1  # a code project: the copy scan's business, not a document folder
            continue
        if rel:
            folders.add(rel)
        for entry in entries:
            child = f"{rel}/{entry.name}" if rel else entry.name
            if entry.is_dir(follow_symlinks=False):
                if fs._SECRET_NAME.search(entry.name):
                    counts.secret_names_skipped += 1
                    continue
                if wc._enter(root, entry, child, others, counts):
                    stack.append((Path(entry.path), child))
            elif not wc._link(entry):
                document = _document(root, entry, child, counts)
                if document is not None:
                    found.append(document)
    return found


def _document(root: wc.Root, entry: os.DirEntry, rel: str, counts: DocumentCounts) -> Document | None:
    if entry.name.startswith((".", "~$")):
        counts.hidden_skipped += 1
        return None
    if fs._SECRET_NAME.search(entry.name):
        counts.secret_names_skipped += 1
        return None
    # On Windows the directory listing carries the size, time and attributes; elsewhere this is lstat. Neither opens.
    stat = entry.stat(follow_symlinks=False)
    attrs = wc.stat_attrs(stat)
    if attrs & (wc._HIDDEN | wc._SYSTEM):
        counts.hidden_skipped += 1
        return None
    document = Document(root.label, rel, int(stat.st_size), int(stat.st_mtime_ns), bool(attrs & wc.CLOUD_ONLY))
    counts.cloud_only_files += document.cloud_only
    return document


# ------------------------------------------------------------------ storage


def connect_listing(path: Path) -> sqlite3.Connection:
    from .lookup_index import SyncedLocationError, synced_root

    synced = synced_root(path)
    if synced:
        raise SyncedLocationError(f"the document listing must not live in a synced folder ({synced}): {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, isolation_level=None)
    conn.executescript(SCHEMA)
    return conn


def write_listing(conn: sqlite3.Connection, result: DocumentScan) -> None:
    """Replace the stored listing with this scan's, in one transaction."""
    if result.counts.unreadable:
        raise ValueError("Unreadable folders prevented a complete comparison. The previous listing was kept.")
    per_root = {label: 0 for label in result.roots}
    conn.execute("BEGIN IMMEDIATE")
    try:
        latest = conn.execute("SELECT MAX(scanned_at) FROM listed_roots").fetchone()[0]
        if latest and datetime.fromisoformat(latest) >= datetime.fromisoformat(result.scanned_at):
            raise ValueError("A newer scan is already saved. The previous listing was kept.")
        _save_comparison(conn, result)
        for table in ("document_fts", "documents", "listed_roots"):
            conn.execute(f"DELETE FROM {table}")
        for document in result.documents:
            doc_id = conn.execute(
                "INSERT INTO documents(root, path, size, mtime_ns, cloud_only) VALUES (?, ?, ?, ?, ?) RETURNING doc_id",
                (document.root, document.path, document.size, document.mtime_ns, int(document.cloud_only)),
            ).fetchone()[0]
            conn.execute("INSERT INTO document_fts(rowid, name, folder) VALUES (?, ?, ?)",
                         (doc_id, document.name, document.folder))
            per_root[document.root] += 1
        conn.executemany("INSERT INTO listed_roots(root, documents, scanned_at) VALUES (?, ?, ?)",
                         [(label, count, result.scanned_at) for label, count in per_root.items()])
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def _save_comparison(conn: sqlite3.Connection, result: DocumentScan) -> None:
    """Compare matching scopes while the previous listing and the write lock are still held."""
    previous = {root: (key, stamp) for root, key, stamp in conn.execute(
        "SELECT root, scope_key, scanned_at FROM comparison_roots JOIN listed_roots USING(root)"
    )}
    conn.execute("DELETE FROM scan_changes")
    conn.execute("DELETE FROM comparison_roots")
    current: dict[str, dict[str, tuple[int, int, int]]] = {root: {} for root in result.roots}
    for doc in result.documents:
        current[doc.root][doc.path] = (doc.size, doc.mtime_ns, int(doc.cloud_only))
    for root, key in result.scope_keys.items():
        old_key, stamp = previous.get(root, (None, None))
        comparable = old_key == key
        conn.execute("INSERT INTO comparison_roots VALUES (?, ?, ?)", (root, key, stamp if comparable else None))
        if comparable:
            older = {path: (size, modified, cloud) for path, size, modified, cloud in conn.execute(
                "SELECT path, size, mtime_ns, cloud_only FROM documents WHERE root=?", (root,)
            )}
            old_folders = {row[0] for row in conn.execute("SELECT path FROM listed_folders WHERE root=?", (root,))}
            for kind, before, after in (("folder", old_folders, result.folders[root]),
                                        ("document", older.keys(), current[root].keys())):
                for change, paths in (("added", after - before), ("missing", before - after)):
                    conn.executemany("INSERT INTO scan_changes VALUES (?, ?, ?, ?)",
                                     ((root, path, kind, change) for path in paths))
            for path in older.keys() & current[root].keys():
                old, new = older[path], current[root][path]
                if old != new:
                    change = "modified" if old[:2] != new[:2] else "availability"
                    conn.execute("INSERT INTO scan_changes VALUES (?, ?, 'document', ?)", (root, path, change))
    conn.execute("DELETE FROM listed_folders")
    conn.executemany("INSERT INTO listed_folders VALUES (?, ?)",
                     ((root, path) for root, paths in result.folders.items() for path in paths))


def _open(path: Path) -> sqlite3.Connection | None:
    """The listing, read-only, or None before the first scan. Opening it creates nothing."""
    if not path.is_file():
        return None
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        conn.execute("SELECT 1 FROM listed_roots LIMIT 1").fetchall()
    except sqlite3.DatabaseError:
        conn.close()
        return None
    return conn


# ------------------------------------------------------------------- search


_COLUMNS = "d.root, d.path, d.size, d.mtime_ns, d.cloud_only"


def listed_handles(path: Path, handles: set[str]) -> set[str]:
    """Resolve exact handles against this machine's listing without touching the files."""
    conn = _open(path)
    if conn is None:
        return set()
    try:
        return {handle for handle in handles if ":" in handle and conn.execute(
            "SELECT 1 FROM documents WHERE root=? AND path=?", handle.split(":", 1)
        ).fetchone()}
    finally:
        conn.close()


def search(path: Path, text: str, *, root: str | None = None, limit: int = 20,
           budget: int = lq.DEFAULT_BUDGET) -> lq.Answer:
    """Business documents whose name or folder matches: exact names first, then every word, then any word."""
    query = lq._describe(f'"{text}"', repo=root, kind=KIND)
    budget = lq.clamp_budget(budget)
    conn = _open(path)
    if conn is None:
        return lq.Answer("search", query, "not_indexed", notes=(NOT_SCANNED,), budget=budget)
    try:
        listed = conn.execute("SELECT root, documents, scanned_at FROM listed_roots ORDER BY root").fetchall()
        if root is not None and root not in {row[0] for row in listed}:
            known = ", ".join(row[0] for row in listed) or "none"
            return lq.Answer("search", query, "not_indexed", budget=budget,
                             notes=(f"root {root!r} is not in the business document listing (listed: {known})",))
        limit = max(1, min(limit, lq.MAX_SEARCH_LIMIT))
        found, loose = _matches(conn, text, root)
        notes = ["no result has every word; these have at least one"] if loose else []
        if len(found) > limit:
            notes.append(f"{len(found)}{'+' if len(found) == FETCH_CAP else ''} matches; raise the limit for more")
        items = [_item(document) for document in found[:limit]]
        items += _text_items(path, text, root, limit - len(items), {item.handle for item in items}, notes)
        text_line = _text_freshness(path)
        freshness = tuple(f"{label}: {count} business documents listed {scanned_at[:16].replace('T', ' ')}Z"
                          + ("" if text_line else " (names only; no file is opened)")
                          for label, count, scanned_at in listed if root is None or label == root)
        freshness += (text_line,) if text_line else ()
        answer = lq.Answer("search", query, "ok" if items else "nothing_found", (), len(items), False, freshness,
                           tuple(notes), budget)
        return lq.fit(answer, items)
    finally:
        conn.close()


def _text_items(path: Path, text: str, root: str | None, room: int, seen: set[str], notes: list[str]) -> list[lq.Item]:
    """Documents whose text has the words, after the name matches, while the limit has room."""
    from . import document_text

    if room <= 0:
        return []
    matches, loose = document_text.text_matches(document_text.text_path(path), text, root=root, limit=room, skip=seen)
    if matches:
        notes.append("after the name matches: documents whose text has "
                     + ("at least one of the words" if loose else "the words") + ", with a snippet")
    return [document_text.match_item(match) for match in matches]


def _text_freshness(path: Path) -> str | None:
    from . import document_text

    return document_text.freshness(document_text.text_path(path))


def count_matches(path: Path, text: str) -> int:
    """How many listed documents match ``text`` (0 before the first scan)."""
    conn = _open(path)
    if conn is None:
        return 0
    try:
        return len(_matches(conn, text, None)[0])
    finally:
        conn.close()


def _matches(conn: sqlite3.Connection, text: str, root: str | None) -> tuple[list[Document], bool]:
    found = _exact(conn, text.strip(), root)
    seen = {document.handle for document in found}
    fts, loose = _fts(conn, re.findall(r"\w+", text.lower()), root)
    found += [document for document in fts if document.handle not in seen]
    return found[:FETCH_CAP], loose


def _exact(conn: sqlite3.Connection, text: str, root: str | None) -> list[Document]:
    """A document named exactly ``text``, or at that path (case does not matter)."""
    if not text:
        return []
    rel = text.replace("\\", "/").strip("/").lower()
    suffix = "%/" + rel.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    where = "(lower(d.path) = ? OR lower(d.path) LIKE ? ESCAPE '\\')"
    params: list[object] = [rel, suffix]
    if root is not None:
        where += " AND d.root = ?"
        params.append(root)
    sql = f"SELECT {_COLUMNS} FROM documents d WHERE {where} ORDER BY d.mtime_ns DESC LIMIT {FETCH_CAP}"
    return [_row(row) for row in conn.execute(sql, params)]


def _fts(conn: sqlite3.Connection, words: list[str], root: str | None) -> tuple[list[Document], bool]:
    """Full-text matches with every word; failing that, with any word. Names weigh more than folders."""
    if not words:
        return [], False
    terms = [f'"{word}"' for word in dict.fromkeys(words)]
    attempts = [(" ".join(terms), False)] + ([(" OR ".join(terms), True)] if len(terms) > 1 else [])
    where = "document_fts MATCH ?" + (" AND d.root = ?" if root is not None else "")
    sql = (f"SELECT {_COLUMNS} FROM document_fts JOIN documents d ON d.doc_id = document_fts.rowid WHERE {where} "
           f"ORDER BY bm25(document_fts, 4.0, 1.0), d.mtime_ns DESC LIMIT {FETCH_CAP}")
    for expression, loose in attempts:
        rows = conn.execute(sql, (expression, root) if root is not None else (expression,)).fetchall()
        if rows:
            return [_row(row) for row in rows], loose
    return [], False


def _row(row: tuple) -> Document:
    root, path, size, mtime_ns, cloud_only = row
    return Document(root, path, int(size), int(mtime_ns), bool(cloud_only))


def _item(document: Document) -> lq.Item:
    modified = datetime.fromtimestamp(document.mtime_ns / 1e9, tz=timezone.utc).strftime("%Y-%m-%d")
    note = f"{_size_text(document.size)}, modified {modified}"
    if document.cloud_only:
        note += ", cloud-only (not on this computer)"
    return lq.Item(handle=document.handle, kind=KIND, note=note)


def _size_text(size: int) -> str:
    for unit, scale in (("GB", 1 << 30), ("MB", 1 << 20), ("KB", 1 << 10)):
        if size >= scale:
            return f"{size / scale:.1f} {unit}"
    return f"{size} bytes"
