"""Business document text (plan: "The map as a working tool", slice M2, groups A and B).

The document listing (``business_documents.py``) holds names only. This module
reads the text of the listed documents that are on this computer, keeps it in
``document-text.sqlite3`` beside the listing, and answers two things from it:

- text search: documents whose text has the words, with a short snippet, after
  the name matches in ``search`` kind ``business``;
- overlaps inside the document folder: documents with the same text
  (``document_copy``) and documents that share most of their wording
  (``document_near``), written to the lookup index's findings so Overlaps and
  gaps lists them under "Inside one project" and agents can look them up.

Types read. Group A: ``.md``, ``.txt``, ``.csv`` and ``.html`` as plain text,
and ``.docx``, ``.xlsx`` and ``.pptx`` from their zipped XML with the standard
library. Group B: ``.pdf`` with ``pypdf``. Outlook mail (group C) is not read.

Read-only rules. A cloud-only file is never opened, because opening one
downloads it: the listing's flag is checked, and the file's attributes are
checked again just before it is read. A file whose size or modified time no
longer matches the listing is left for the next scan. Files are opened for
reading only. With ``verify`` the metadata roots are snapshotted before and
after, and the run is discarded if any cloud-only file became local or more
changed than a background sync does, as the listing scan does.

The run is incremental: a document whose size and modified time match the
stored ones is not read again, and documents no longer listed are dropped.
The text stays in local state and never goes into git.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import sqlite3
import time
import zipfile
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree

from . import business_documents as documents
from . import findings as fs
from . import lookup_query as lq
from . import working_copies as wc

GROUP_A = frozenset({".md", ".txt", ".csv", ".html", ".htm", ".docx", ".xlsx", ".pptx"})
GROUP_B = frozenset({".pdf"})
READ_TYPES = GROUP_A | GROUP_B
MAX_FILE_BYTES = 50 * 1024 * 1024  # larger files are recorded as too large, not read
MAX_TEXT_CHARS = 1_000_000  # text kept per document
MAX_ZIP_BYTES = 200 * 1024 * 1024  # uncompressed XML read from one Office file
MAX_PDF_PAGES = 500
COMPARE_CHARS = 60_000  # text compared per document when looking for near-duplicates
NOT_READ = "no document text yet; read it with: python -m backend.lookup documents text"

READ, NO_TEXT, TOO_LARGE, UNREADABLE, ENCRYPTED = "read", "no_text", "too_large", "unreadable", "encrypted"

SCHEMA = """
CREATE TABLE IF NOT EXISTS texts (
    text_id INTEGER PRIMARY KEY,
    root TEXT NOT NULL,
    path TEXT NOT NULL,
    size INTEGER NOT NULL,
    mtime_ns INTEGER NOT NULL,
    status TEXT NOT NULL,
    chars INTEGER NOT NULL,
    text_hash TEXT,
    UNIQUE (root, path)
);
CREATE VIRTUAL TABLE IF NOT EXISTS text_fts USING fts5(body, tokenize = 'porter unicode61');
CREATE TABLE IF NOT EXISTS text_run (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

logging.getLogger("pypdf").setLevel(logging.ERROR)  # malformed PDFs warn on every page


def text_path(index_file: Path) -> Path:
    return index_file.with_name("document-text.sqlite3")


# ------------------------------------------------------------------ reading


class _HtmlText(HTMLParser):
    """Visible text of an HTML page: scripts and styles dropped, block ends as line breaks."""

    _BLOCKS = frozenset({"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.hidden = 0

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag in ("script", "style"):
            self.hidden += 1
        elif tag in self._BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style"):
            self.hidden = max(0, self.hidden - 1)
        elif tag in self._BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            self.parts.append(data)


def _decode(raw: bytes) -> str:
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def _html(raw: bytes) -> str:
    parser = _HtmlText()
    parser.feed(_decode(raw))
    parser.close()
    return "".join(parser.parts)


def _xml_text(stream, breaks: frozenset[str]) -> Iterable[str]:
    """The text runs of an Office XML part: ``t`` elements, with a line break after each ``breaks`` element."""
    for _, element in ElementTree.iterparse(stream, events=("end",)):
        name = element.tag.rsplit("}", 1)[-1]
        if name == "t" and element.text:
            yield element.text
        elif name == "tab":
            yield "\t"
        elif name in breaks or name in ("br", "cr"):
            yield "\n"
        if name in breaks:
            element.clear()  # keep memory flat on long parts


def _part_number(name: str) -> tuple[int, str]:
    digits = re.findall(r"\d+", PurePosixPath(name).name)
    return (int(digits[-1]) if digits else 0, name)


def _office(path: Path, suffix: str) -> str:
    """Text from a .docx, .xlsx or .pptx: the parts that hold the body, read in order, size-capped."""
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if suffix == ".docx":
            parts = [n for n in ("word/document.xml", "word/footnotes.xml", "word/endnotes.xml") if n in names]
            breaks = frozenset({"p"})
        elif suffix == ".pptx":
            parts = sorted((n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)), key=_part_number)
            breaks = frozenset({"p"})
        else:  # .xlsx: shared strings hold most cell text; inline strings sit in the sheets
            parts = [n for n in ("xl/sharedStrings.xml",) if n in names] + sorted(
                (n for n in names if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)), key=_part_number)
            breaks = frozenset({"si", "row"})
        budget = MAX_ZIP_BYTES
        chunks: list[str] = []
        for part in parts:
            size = archive.getinfo(part).file_size
            if size > budget:
                break
            budget -= size
            with archive.open(part) as stream:
                chunks.extend(_xml_text(stream, breaks))
            chunks.append("\n")
        return "".join(chunks)


class Encrypted(Exception):
    """A PDF that needs a password."""


def _pdf(path: Path) -> str:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    if reader.is_encrypted:
        try:
            if not reader.decrypt(""):
                raise Encrypted
        except Encrypted:
            raise
        except Exception as error:  # an unsupported cipher counts as locked
            raise Encrypted from error
    return "\n".join((page.extract_text() or "") for page in reader.pages[:MAX_PDF_PAGES])


def extract(path: Path, suffix: str) -> str:
    """The raw text of one local file of a type in ``READ_TYPES``."""
    if suffix in (".docx", ".xlsx", ".pptx"):
        return _office(path, suffix)
    if suffix == ".pdf":
        return _pdf(path)
    raw = path.read_bytes()
    return _html(raw) if suffix in (".html", ".htm") else _decode(raw)


def normalise(text: str) -> str:
    """Runs of spaces collapsed, lines trimmed, blank runs dropped, capped at ``MAX_TEXT_CHARS``."""
    lines = (" ".join(line.split()) for line in text.replace("\r", "\n").replace("\f", "\n").split("\n"))
    return "\n".join(line for line in lines if line)[:MAX_TEXT_CHARS]


@dataclass(frozen=True)
class Read:
    status: str
    text: str = ""


def read_document(root: Path, document: documents.Document) -> Read | None:
    """The document's text and status, or None when it must be left for the next scan.

    None means the file is cloud-only now, is gone, or no longer matches the listing; such a file
    is not opened. Everything else is opened for reading only.
    """
    full = root.joinpath(*PurePosixPath(document.path).parts)
    try:
        stat = full.lstat()  # attributes only; this does not open the file's data
    except OSError:
        return None
    if wc.stat_attrs(stat) & wc.CLOUD_ONLY or (stat.st_size, stat.st_mtime_ns) != (document.size, document.mtime_ns):
        return None
    if document.size > MAX_FILE_BYTES:
        return Read(TOO_LARGE)
    try:
        text = normalise(extract(full, PurePosixPath(document.path).suffix.lower()))
    except Encrypted:
        return Read(ENCRYPTED)
    except Exception:  # a damaged or unusual file: recorded, and read again only once it changes
        return Read(UNREADABLE)
    return Read(READ, text) if text else Read(NO_TEXT)


# ------------------------------------------------------------------ the run


@dataclass
class TextRun:
    read: int = 0
    kept: int = 0
    removed: int = 0
    left: int = 0  # cloud-only now or changed since the listing: left for the next scan
    statuses: Counter = field(default_factory=Counter)
    seconds: float = 0.0
    findings: int = 0


def connect_text(path: Path) -> sqlite3.Connection:
    from .lookup_index import SyncedLocationError, synced_root

    synced = synced_root(path)
    if synced:
        raise SyncedLocationError(f"the document text must not live in a synced folder ({synced}): {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, isolation_level=None)
    conn.executescript(SCHEMA)
    return conn


def wanted_documents(listing: sqlite3.Connection, labels: set[str]) -> list[documents.Document]:
    """Listed documents of a readable type, cloud-only ones included: their text is kept while unchanged."""
    rows = listing.execute("SELECT root, path, size, mtime_ns, cloud_only FROM documents")
    return [doc for doc in (documents._row(row) for row in rows)
            if doc.root in labels and PurePosixPath(doc.path).suffix.lower() in READ_TYPES]


def refresh_text(index_file: Path, *, verify: bool, report: Callable[[str], None],
                 index: sqlite3.Connection | None = None) -> TextRun:
    """Read the text of new and changed documents, drop the ones no longer listed, and find overlaps.

    With ``index`` (the lookup index), the document overlaps replace the stored ones there.
    """
    started = time.perf_counter()
    roots_file = wc.roots_path(index_file)
    try:
        metadata = [root for root in wc.load_roots(roots_file) if root.mode == "metadata"]
    except (OSError, ValueError) as error:
        raise documents.ScanConfigurationError(f"{roots_file.name}: {error}") from error
    if not metadata:
        raise ValueError(f"{roots_file.name} lists no metadata root. Configure a document folder first.")
    output = text_path(index_file)
    if protected := wc.protected_output_root(metadata, output):
        raise documents.ScanConfigurationError(f"Document text must be stored outside metadata root {protected.label}.")
    listing = documents._open(documents.listing_path(index_file))
    if listing is None:
        raise ValueError("No document listing yet. Run: python -m backend.lookup documents scan")
    with closing(listing):
        wanted = wanted_documents(listing, {root.label for root in metadata})
    paths = {root.label: root.path for root in metadata}
    before = {root.label: wc.metadata_snapshot(root.path) for root in metadata} if verify else {}
    run = TextRun()
    with closing(connect_text(output)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            _read_changed(conn, wanted, paths, run)
            if verify and (problem := wc.verification_problem(metadata, before, report)):
                raise ValueError(f"Document text discarded after verification failed. {problem}")
            conn.execute("INSERT OR REPLACE INTO text_run VALUES ('read_at', ?)",
                         (datetime.now(tz=timezone.utc).isoformat(timespec="seconds"),))
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        found = find_overlaps(conn)
    if index is not None:
        write_findings(index, found)
    run.findings = len(found)
    run.seconds = round(time.perf_counter() - started, 1)
    statuses = "".join(f"; {status} {count}" for status, count in sorted(run.statuses.items()))
    report(f"document text: {run.read} read, {run.kept} unchanged, {run.removed} dropped, {run.left} not read "
           f"(cloud-only, or changed since the listing) in {run.seconds} s{statuses}; "
           f"{run.findings} overlaps inside the document folders")
    return run


def _read_changed(conn: sqlite3.Connection, wanted: Sequence[documents.Document], roots: dict[str, Path],
                  run: TextRun) -> None:
    stored = {(root, path): (size, mtime, text_id) for text_id, root, path, size, mtime in conn.execute(
        "SELECT text_id, root, path, size, mtime_ns FROM texts")}
    keep: set[tuple[str, str]] = set()
    for document in wanted:
        key = (document.root, document.path)
        keep.add(key)
        known = stored.get(key)
        if known and known[:2] == (document.size, document.mtime_ns):
            run.kept += 1  # unchanged: its text still holds, even if the file is cloud-only now
            continue
        result = None if document.cloud_only else read_document(roots[document.root], document)
        if result is None:
            run.left += 1
            keep.discard(key)  # read it once it is local and listed again
            continue
        run.read += 1
        run.statuses[result.status] += 1
        if known:
            _drop(conn, known[2])
        text_id = conn.execute(
            "INSERT INTO texts(root, path, size, mtime_ns, status, chars, text_hash) VALUES (?, ?, ?, ?, ?, ?, ?) "
            "RETURNING text_id",
            (document.root, document.path, document.size, document.mtime_ns, result.status, len(result.text),
             hashlib.sha256(result.text.encode()).hexdigest() if result.text else None)).fetchone()[0]
        if result.text:
            conn.execute("INSERT INTO text_fts(rowid, body) VALUES (?, ?)", (text_id, result.text))
    for key, (_, _, text_id) in stored.items():
        if key not in keep:
            _drop(conn, text_id)
            run.removed += 1


def _drop(conn: sqlite3.Connection, text_id: int) -> None:
    conn.execute("DELETE FROM text_fts WHERE rowid = ?", (text_id,))
    conn.execute("DELETE FROM texts WHERE text_id = ?", (text_id,))


# ----------------------------------------------------------------- overlaps


COPY_ACTION = "Keep one copy and archive or delete the others; check which one is current first."
NEAR_ACTION = "Merge into one document, or mark which copy is current; the others may be older drafts."


def find_overlaps(conn: sqlite3.Connection) -> list[fs.Finding]:
    """Documents with the same text, then documents sharing most of their wording, inside each root."""
    rows = conn.execute(
        "SELECT t.root, t.path, t.text_hash, f.body FROM texts t JOIN text_fts f ON f.rowid = t.text_id "
        "WHERE t.status = ? AND t.chars >= ? ORDER BY t.root, t.path", (READ, fs.MIN_FILE_CHARS)).fetchall()
    found: list[fs.Finding] = []
    group_of: dict[str, int] = {}
    by_hash: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for root, path, text_hash, _ in rows:
        by_hash.setdefault((root, text_hash), []).append((root, path))
    for number, members in enumerate(m for m in by_hash.values() if len(m) > 1):
        keys = [f"{root}:{path}" for root, path in members]
        group_of.update((key, number) for key in keys)
        found.append(fs.Finding("overlap", fs.DOCUMENT_COPY, fs.fingerprint(fs.DOCUMENT_COPY, *keys),
                                tuple(fs.Location(root, path) for root, path in members), 1.0, COPY_ACTION,
                                f"{len(members)} documents with the same text"))
    for root in sorted({row[0] for row in rows}):
        docs = [fs.SourceFile(r, path, body[:COMPARE_CHARS]) for r, path, _, body in rows if r == root]
        for block in fs.clone_classes(docs, fs.doc_tokens, fs.DOC_K, fs.DOC_WINDOW, fs.DOC_MIN_SHARED):
            if block.score < fs.NEAR_DUPLICATE_SCORE or fs._one_exact_group(block.files, group_of):
                continue
            found.append(fs.Finding(
                "overlap", fs.DOCUMENT_NEAR, fs.fingerprint(fs.DOCUMENT_NEAR, *(f.key for f in block.files)),
                block.locations(with_lines=False), round(block.score, 3), NEAR_ACTION,
                f"{len(block.files)} documents share {block.score:.0%} of the smallest one's wording"))
    return found


def write_findings(index: sqlite3.Connection, found: Sequence[fs.Finding]) -> None:
    """Replace the document overlaps in the lookup index; the other findings stay."""
    methods = (fs.DOCUMENT_COPY, fs.DOCUMENT_NEAR)
    index.execute("BEGIN IMMEDIATE")
    try:
        index.execute("DELETE FROM finding_locations WHERE finding_id IN "
                      "(SELECT finding_id FROM findings WHERE method IN (?, ?))", methods)
        index.execute("DELETE FROM findings WHERE method IN (?, ?)", methods)
        seen: set[str] = set()
        for finding in found:
            if finding.fingerprint not in seen:
                seen.add(finding.fingerprint)
                fs._insert_finding(index, finding)
        index.execute("COMMIT")
    except BaseException:
        index.execute("ROLLBACK")
        raise


# ------------------------------------------------------------------- search


def _open(path: Path) -> sqlite3.Connection | None:
    """The text store, read-only, or None before the first run. Opening it creates nothing."""
    if not path.is_file():
        return None
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        conn.execute("SELECT 1 FROM texts LIMIT 1").fetchall()
    except sqlite3.DatabaseError:
        conn.close()
        return None
    return conn


@dataclass(frozen=True)
class TextMatch:
    document: documents.Document
    snippet: str


def text_matches(path: Path, text: str, *, root: str | None, limit: int,
                 skip: set[str] = frozenset()) -> tuple[list[TextMatch], bool]:
    """Documents whose text has every word (failing that, any word), best first, with a snippet.

    The second value says the any-word fallback was used.
    """
    conn = _open(path)
    words = list(dict.fromkeys(re.findall(r"\w+", text.lower())))
    if conn is None or not words:
        if conn is not None:
            conn.close()
        return [], False
    terms = [f'"{word}"' for word in words]
    attempts = [(" ".join(terms), False)] + ([(" OR ".join(terms), True)] if len(terms) > 1 else [])
    where = "text_fts MATCH ?" + (" AND t.root = ?" if root is not None else "")
    sql = ("SELECT t.root, t.path, t.size, t.mtime_ns, snippet(text_fts, 0, '', '', '…', 14) FROM text_fts "
           f"JOIN texts t ON t.text_id = text_fts.rowid WHERE {where} ORDER BY bm25(text_fts) LIMIT ?")
    try:
        for expression, loose in attempts:
            params: list[object] = [expression] + ([root] if root is not None else []) + [limit + len(skip)]
            matches = [TextMatch(documents.Document(r, p, int(s), int(m), False), " ".join(snip.split()))
                       for r, p, s, m, snip in conn.execute(sql, params)]
            matches = [m for m in matches if m.document.handle not in skip][:limit]
            if matches:
                return matches, loose
        return [], False
    finally:
        conn.close()


def freshness(path: Path) -> str | None:
    """One line on how much text is held and when it was read, or None before the first run."""
    conn = _open(path)
    if conn is None:
        return None
    try:
        read = conn.execute("SELECT COUNT(*) FROM texts WHERE status = ?", (READ,)).fetchone()[0]
        stamp = (conn.execute("SELECT value FROM text_run WHERE key = 'read_at'").fetchone() or ("",))[0]
        return f"text of {read} local documents read {stamp[:16].replace('T', ' ')}Z (cloud-only files are not read)"
    finally:
        conn.close()


def match_item(match: TextMatch) -> lq.Item:
    item = documents._item(match.document)
    return lq.Item(handle=item.handle, kind=item.kind,
                   note=f"{item.note}; text: \"{match.snippet}\"")
