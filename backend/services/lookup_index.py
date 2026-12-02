"""Derived SQLite lookup index over per-repository Graphify graphs.

The index is rebuilt from each repository's ``graphify-out/graph.json`` and can
be deleted at any time. It holds:

- ``repos`` and ``repo_meta``: one row per repository, with the graph's commit,
  Graphify version, file hash and index build time (for freshness answers).
- ``nodes``: symbols and documents defined in the repository, each with a
  stable ``uid`` minted from repository, relative path and symbol, so it does
  not change when Graphify changes its own node ID scheme.
- ``links``: relations between two indexed nodes, indexed in both directions.
- ``unresolved``: references from an indexed node to a name the repository
  does not define (external modules, framework classes). A later step can
  resolve these across repositories.
- ``node_fts``: FTS5 full-text table over labels, paths and label words.

Rebuilding one repository replaces only that repository's rows, in a single
transaction. The index must live outside synced folders (OneDrive and similar),
because SQLite files and sync clients do not mix.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

SCHEMA_VERSION = 3  # 2: FTS uses the Porter stemmer; 3: findings tables and the graph's mtime

# Relations that place one node inside another; used to qualify repeated names.
_CONTAINER_RELATIONS = ("contains", "method")
_SYNC_ENV_VARS = ("OneDrive", "OneDriveCommercial", "OneDriveConsumer")
_SYNC_FOLDER_PREFIXES = ("onedrive", "dropbox", "google drive", "icloud drive", "iclouddrive")
_SYNC_FOLDER_NAMES = ("cloudstorage",)  # macOS File Provider root for synced drives

_SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_info (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS repos (
    repo_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    root TEXT NOT NULL,
    graph_path TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS repo_meta (
    repo_id INTEGER PRIMARY KEY REFERENCES repos(repo_id) ON DELETE CASCADE,
    commit_sha TEXT,
    graphify_version TEXT,
    graph_sha256 TEXT NOT NULL,
    graph_mtime_ns INTEGER NOT NULL,
    built_at TEXT NOT NULL,
    node_count INTEGER NOT NULL,
    link_count INTEGER NOT NULL,
    unresolved_count INTEGER NOT NULL,
    skipped_link_count INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS nodes (
    node_id INTEGER PRIMARY KEY,
    repo_id INTEGER NOT NULL REFERENCES repos(repo_id) ON DELETE CASCADE,
    uid TEXT NOT NULL UNIQUE,
    graph_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    label TEXT NOT NULL,
    path TEXT NOT NULL,
    line INTEGER,
    file_type TEXT,
    node_kind TEXT,
    UNIQUE (repo_id, graph_id)
);
CREATE INDEX IF NOT EXISTS nodes_by_path ON nodes(repo_id, path);
CREATE TABLE IF NOT EXISTS links (
    repo_id INTEGER NOT NULL REFERENCES repos(repo_id) ON DELETE CASCADE,
    src INTEGER NOT NULL REFERENCES nodes(node_id) ON DELETE CASCADE,
    dst INTEGER NOT NULL REFERENCES nodes(node_id) ON DELETE CASCADE,
    relation TEXT NOT NULL,
    confidence TEXT,
    score REAL,
    path TEXT,
    line INTEGER
);
CREATE INDEX IF NOT EXISTS links_out ON links(src, relation);
CREATE INDEX IF NOT EXISTS links_in ON links(dst, relation);
CREATE INDEX IF NOT EXISTS links_by_repo ON links(repo_id);
CREATE TABLE IF NOT EXISTS unresolved (
    repo_id INTEGER NOT NULL REFERENCES repos(repo_id) ON DELETE CASCADE,
    node_id INTEGER NOT NULL REFERENCES nodes(node_id) ON DELETE CASCADE,
    direction TEXT NOT NULL CHECK (direction IN ('out', 'in')),
    name TEXT NOT NULL,
    external INTEGER NOT NULL,
    relation TEXT NOT NULL,
    path TEXT,
    line INTEGER
);
CREATE INDEX IF NOT EXISTS unresolved_by_name ON unresolved(name);
CREATE INDEX IF NOT EXISTS unresolved_by_node ON unresolved(node_id);
CREATE INDEX IF NOT EXISTS unresolved_by_repo ON unresolved(repo_id);
CREATE VIRTUAL TABLE IF NOT EXISTS node_fts USING fts5(label, path, words, tokenize = 'porter unicode61');
CREATE TABLE IF NOT EXISTS findings (
    finding_id INTEGER PRIMARY KEY,
    fingerprint TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL CHECK (kind IN ('overlap', 'gap')),
    method TEXT NOT NULL,
    score REAL NOT NULL,
    action TEXT NOT NULL,
    detail TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS finding_locations (
    finding_id INTEGER NOT NULL REFERENCES findings(finding_id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    repo TEXT NOT NULL,
    path TEXT NOT NULL,
    start_line INTEGER,
    end_line INTEGER,
    PRIMARY KEY (finding_id, position)
);
CREATE INDEX IF NOT EXISTS finding_locations_by_repo ON finding_locations(repo);
CREATE TABLE IF NOT EXISTS finding_checks (
    repo TEXT NOT NULL,
    check_name TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pass', 'fail', 'skip', 'unknown')),
    PRIMARY KEY (repo, check_name)
);
CREATE TABLE IF NOT EXISTS findings_scan (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

_TABLES = (
    "finding_locations", "findings", "finding_checks", "findings_scan",
    "node_fts", "unresolved", "links", "nodes", "repo_meta", "repos", "schema_info",
)


class GraphFormatError(ValueError):
    """The graph file is not a Graphify node-link graph this index can read."""


class SyncedLocationError(ValueError):
    """The index path is inside a folder a sync client manages."""


@dataclass(frozen=True)
class RepoBuildResult:
    repo: str
    node_count: int
    link_count: int
    unresolved_count: int
    skipped_link_count: int
    commit_sha: str | None
    graphify_version: str | None


@dataclass
class _Node:
    graph_id: str
    label: str
    path: str
    line: int | None
    file_type: str | None
    node_kind: str | None
    words: str
    symbol: str = ""


# (source graph id, target graph id, relation, confidence, score, path, line)
_LinkRow = tuple[str, str, str, str | None, float | None, str | None, int | None]
# (indexed node graph id, direction, name, external, relation, path, line)
_UnresolvedRow = tuple[str, str, str, int, str, str | None, int | None]


@dataclass
class _Prepared:
    nodes: list[_Node]
    links: list[_LinkRow]
    unresolved: list[_UnresolvedRow]
    skipped_link_count: int
    commit_sha: str | None
    graphify_version: str | None
    graph_sha256: str
    graph_mtime_ns: int


# ---------------------------------------------------------------- public API


def connect(db_path: Path) -> sqlite3.Connection:
    """Open (creating if needed) the index at ``db_path``.

    Raises ``SyncedLocationError`` when the path is inside a synced folder.
    """
    synced = synced_root(db_path)
    if synced:
        raise SyncedLocationError(f"lookup index must not live in a synced folder ({synced}): {db_path}")
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, isolation_level=None)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    _ensure_schema(conn)
    return conn


def build_repo(
    conn: sqlite3.Connection,
    name: str,
    repo_root: Path,
    graph_path: Path | None = None,
    *,
    built_at: str | None = None,
) -> RepoBuildResult:
    """Replace one repository's rows with the contents of its graph file.

    The graph is parsed before the write starts, and the write is a single
    transaction, so a failure leaves the previous rows for this repository
    (and every other repository) untouched.
    """
    name = name.strip()
    if not name:
        raise ValueError("repository name must not be empty")
    graph_path = graph_path or repo_root / "graphify-out" / "graph.json"
    prepared = _prepare(graph_path, repo_root)
    built_at = built_at or datetime.now(tz=timezone.utc).isoformat()

    conn.execute("BEGIN IMMEDIATE")
    try:
        repo_id = _upsert_repo(conn, name, repo_root, graph_path)
        _delete_repo_rows(conn, repo_id)
        node_ids = _insert_nodes(conn, repo_id, name, prepared.nodes)
        _insert_links(conn, repo_id, node_ids, prepared.links)
        _insert_unresolved(conn, repo_id, node_ids, prepared.unresolved)
        _write_meta(conn, repo_id, prepared, built_at)
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise

    return RepoBuildResult(
        repo=name,
        node_count=len(prepared.nodes),
        link_count=len(prepared.links),
        unresolved_count=len(prepared.unresolved),
        skipped_link_count=prepared.skipped_link_count,
        commit_sha=prepared.commit_sha,
        graphify_version=prepared.graphify_version,
    )


def remove_repo(conn: sqlite3.Connection, name: str) -> bool:
    """Delete one repository and all its rows. Returns False if it was absent."""
    row = conn.execute("SELECT repo_id FROM repos WHERE name = ?", (name,)).fetchone()
    if row is None:
        return False
    conn.execute("BEGIN IMMEDIATE")
    try:
        _delete_repo_rows(conn, row[0])
        conn.execute("DELETE FROM repos WHERE repo_id = ?", (row[0],))
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    return True


def mint_uid(repo: str, path: str, symbol: str) -> str:
    """Stable node identity: ``<repo>:<relative path>#<symbol>``."""
    return f"{repo}:{path}#{symbol}"


def synced_root(path: Path) -> str | None:
    """Return the sync root or folder name that ``path`` falls under, if any."""
    resolved = Path(path).expanduser().resolve()
    for var in _SYNC_ENV_VARS:
        root = os.environ.get(var, "").strip()
        if root and resolved.is_relative_to(Path(root).expanduser().resolve()):
            return root
    for part in resolved.parts:
        lowered = part.lower()
        if lowered.startswith(_SYNC_FOLDER_PREFIXES) or lowered in _SYNC_FOLDER_NAMES:
            return part
    return None


# ------------------------------------------------------------ graph parsing


def _prepare(graph_path: Path, repo_root: Path) -> _Prepared:
    mtime_ns = graph_path.stat().st_mtime_ns  # before reading, so a write during the read shows as a change
    raw = graph_path.read_bytes()
    graph = _parse_graph(raw, graph_path)
    nodes_raw = graph["nodes"]
    links_raw = graph.get("links", graph.get("edges"))

    resolved: dict[str, _Node] = {}
    placeholders: dict[str, dict] = {}
    for node in nodes_raw:
        graph_id = str(node["id"])
        if graph_id in resolved or graph_id in placeholders:
            raise GraphFormatError(f"duplicate node id {graph_id!r} in {graph_path}")
        path = _relative_path(node.get("source_file"), repo_root)
        if path:
            resolved[graph_id] = _to_node(node, graph_id, path)
        else:
            placeholders[graph_id] = node

    links, unresolved, skipped = _split_links(links_raw, resolved, placeholders, repo_root)
    _mint_symbols(resolved, links_raw)
    meta = graph.get("graph") if isinstance(graph.get("graph"), dict) else {}
    return _Prepared(
        nodes=list(resolved.values()),
        links=links,
        unresolved=unresolved,
        skipped_link_count=skipped,
        commit_sha=_optional_str(graph.get("built_at_commit")),
        graphify_version=_optional_str(meta.get("graphify_version")),
        graph_sha256=hashlib.sha256(raw).hexdigest(),
        graph_mtime_ns=mtime_ns,
    )


def _parse_graph(raw: bytes, graph_path: Path) -> dict:
    try:
        graph = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise GraphFormatError(f"{graph_path} is not valid JSON: {exc}") from exc
    if not isinstance(graph, dict) or not isinstance(graph.get("nodes"), list):
        raise GraphFormatError(f"{graph_path} has no 'nodes' list")
    if not isinstance(graph.get("links", graph.get("edges")), list):
        raise GraphFormatError(f"{graph_path} has no 'links' list")
    if not all(isinstance(node, dict) and "id" in node for node in graph["nodes"]):
        raise GraphFormatError(f"{graph_path} has a node without an id")
    return graph


def _to_node(node: dict, graph_id: str, path: str) -> _Node:
    label = str(node.get("label") or graph_id)
    metadata = node.get("metadata") if isinstance(node.get("metadata"), dict) else {}
    word_sources = [label, str(metadata.get("type_path") or "")]
    return _Node(
        graph_id=graph_id,
        label=label,
        path=path,
        line=_parse_line(node.get("source_location")),
        file_type=_optional_str(node.get("file_type")),
        node_kind=_optional_str(node.get("node_kind")),
        words=" ".join(word for source in word_sources for word in label_words(source)),
    )


def _split_links(
    links_raw: list,
    resolved: dict[str, _Node],
    placeholders: dict[str, dict],
    repo_root: Path,
) -> tuple[list[_LinkRow], list[_UnresolvedRow], int]:
    """Sort links into indexed links, unresolved references and skipped links."""
    links: list[_LinkRow] = []
    unresolved: list[_UnresolvedRow] = []
    skipped = 0
    for link in links_raw:
        if not isinstance(link, dict):
            skipped += 1
            continue
        source, target = str(link.get("source")), str(link.get("target"))
        relation = str(link.get("relation") or "related")
        path = _relative_path(link.get("source_file"), repo_root) or None
        line = _parse_line(link.get("source_location"))
        if source in resolved and target in resolved:
            links.append(_link_row(link, source, target, relation, path, line))
        elif source in resolved and target in placeholders:
            unresolved.append(_unresolved_row(source, "out", placeholders[target], target, relation, path, line))
        elif target in resolved and source in placeholders:
            unresolved.append(_unresolved_row(target, "in", placeholders[source], source, relation, path, line))
        else:
            skipped += 1
    return links, unresolved, skipped


def _link_row(link: dict, source: str, target: str, relation: str, path: str | None, line: int | None) -> _LinkRow:
    score = link.get("confidence_score")
    numeric_score = float(score) if isinstance(score, (int, float)) else None
    return (source, target, relation, _optional_str(link.get("confidence")), numeric_score, path, line)


def _unresolved_row(
    node_graph_id: str,
    direction: str,
    placeholder: dict,
    placeholder_id: str,
    relation: str,
    path: str | None,
    line: int | None,
) -> _UnresolvedRow:
    name = str(placeholder.get("label") or placeholder_id)
    external = int(bool(placeholder.get("external")))
    return (node_graph_id, direction, name, external, relation, path, line)


def _mint_symbols(resolved: dict[str, _Node], links_raw: list) -> None:
    """Give each node a symbol unique within its repository.

    The symbol is the node's label. When several nodes in one file share a
    label, each is qualified with its container's label; any remaining ties
    get a ``~2``, ``~3`` suffix in line order.
    """
    parents = _container_labels(resolved, links_raw)
    label_counts = Counter((node.path, node.label) for node in resolved.values())
    for node in resolved.values():
        repeated = label_counts[(node.path, node.label)] > 1
        node.symbol = _qualify(node.label, parents.get(node.graph_id)) if repeated else node.label

    taken: set[tuple[str, str]] = set()
    for node in sorted(resolved.values(), key=lambda node: (node.path, node.line or 0, node.graph_id)):
        symbol, suffix = node.symbol, 2
        while (node.path, symbol) in taken:
            symbol = f"{node.symbol}~{suffix}"
            suffix += 1
        node.symbol = symbol
        taken.add((node.path, symbol))


def _container_labels(resolved: dict[str, _Node], links_raw: list) -> dict[str, str]:
    """Map a node to the label of the node that contains it in the same file."""
    parents: dict[str, str] = {}
    for link in sorted(
        (link for link in links_raw if isinstance(link, dict) and link.get("relation") in _CONTAINER_RELATIONS),
        key=lambda link: str(link.get("source")),
    ):
        parent = resolved.get(str(link.get("source")))
        child = resolved.get(str(link.get("target")))
        if not parent or not child or child.graph_id in parents:
            continue
        if parent.path == child.path and parent.label != PurePosixPath(child.path).name:
            parents[child.graph_id] = parent.label
    return parents


def _qualify(label: str, parent_label: str | None) -> str:
    if not parent_label:
        return label
    separator = "" if label.startswith(".") else " > "
    return f"{parent_label}{separator}{label}"


def _relative_path(source_file: object, repo_root: Path) -> str:
    text = str(source_file or "").strip().replace("\\", "/")
    if not text:
        return ""
    candidate = Path(text)
    if candidate.is_absolute():
        try:
            return candidate.resolve().relative_to(repo_root.resolve()).as_posix()
        except ValueError:
            return candidate.as_posix()
    return PurePosixPath(text).as_posix()


def _parse_line(location: object) -> int | None:
    match = re.match(r"L(\d+)", str(location or ""))
    return int(match.group(1)) if match else None


def label_words(text: str) -> list[str]:
    """Split identifiers into lowercase words: ``runGraphifyAsk`` -> run graphify ask."""
    spaced = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", text)
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", spaced)
    return [word.lower() for word in re.split(r"[^0-9A-Za-z]+", spaced) if word]


def _optional_str(value: object) -> str | None:
    text = str(value).strip() if value is not None else ""
    return text or None


# ------------------------------------------------------------------ writing


def _ensure_schema(conn: sqlite3.Connection) -> None:
    """Create the schema; drop and recreate it when the stored version differs.

    The index is derived data, so a schema change rebuilds rather than migrates.
    """
    try:
        row = conn.execute("SELECT value FROM schema_info WHERE key = 'schema_version'").fetchone()
    except sqlite3.OperationalError:
        row = None
    if row is not None and row[0] != str(SCHEMA_VERSION):
        for table in _TABLES:
            conn.execute(f"DROP TABLE IF EXISTS {table}")
    conn.executescript(_SCHEMA)
    conn.execute(
        "INSERT OR REPLACE INTO schema_info(key, value) VALUES ('schema_version', ?)",
        (str(SCHEMA_VERSION),),
    )


def _upsert_repo(conn: sqlite3.Connection, name: str, repo_root: Path, graph_path: Path) -> int:
    row = conn.execute(
        "INSERT INTO repos(name, root, graph_path) VALUES (?, ?, ?) "
        "ON CONFLICT(name) DO UPDATE SET root = excluded.root, graph_path = excluded.graph_path "
        "RETURNING repo_id",
        (name, str(repo_root), str(graph_path)),
    ).fetchone()
    return int(row[0])


def _delete_repo_rows(conn: sqlite3.Connection, repo_id: int) -> None:
    conn.execute("DELETE FROM node_fts WHERE rowid IN (SELECT node_id FROM nodes WHERE repo_id = ?)", (repo_id,))
    for table in ("unresolved", "links", "nodes", "repo_meta"):
        conn.execute(f"DELETE FROM {table} WHERE repo_id = ?", (repo_id,))


def _insert_nodes(conn: sqlite3.Connection, repo_id: int, repo: str, nodes: list[_Node]) -> dict[str, int]:
    conn.executemany(
        "INSERT INTO nodes(repo_id, uid, graph_id, symbol, label, path, line, file_type, node_kind) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (repo_id, mint_uid(repo, n.path, n.symbol), n.graph_id, n.symbol, n.label, n.path, n.line,
             n.file_type, n.node_kind)
            for n in nodes
        ],
    )
    node_ids = {
        graph_id: node_id
        for graph_id, node_id in conn.execute("SELECT graph_id, node_id FROM nodes WHERE repo_id = ?", (repo_id,))
    }
    conn.executemany(
        "INSERT INTO node_fts(rowid, label, path, words) VALUES (?, ?, ?, ?)",
        [(node_ids[n.graph_id], n.label, n.path, n.words) for n in nodes],
    )
    return node_ids


def _insert_links(conn: sqlite3.Connection, repo_id: int, node_ids: dict[str, int], links: list[_LinkRow]) -> None:
    conn.executemany(
        "INSERT INTO links(repo_id, src, dst, relation, confidence, score, path, line) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [(repo_id, node_ids[src], node_ids[dst], *rest) for src, dst, *rest in links],
    )


def _insert_unresolved(
    conn: sqlite3.Connection, repo_id: int, node_ids: dict[str, int], rows: list[_UnresolvedRow]
) -> None:
    conn.executemany(
        "INSERT INTO unresolved(repo_id, node_id, direction, name, external, relation, path, line) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [(repo_id, node_ids[node], *rest) for node, *rest in rows],
    )


def _write_meta(conn: sqlite3.Connection, repo_id: int, prepared: _Prepared, built_at: str) -> None:
    conn.execute(
        "INSERT INTO repo_meta(repo_id, commit_sha, graphify_version, graph_sha256, graph_mtime_ns, built_at, "
        "node_count, link_count, unresolved_count, skipped_link_count) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            repo_id, prepared.commit_sha, prepared.graphify_version, prepared.graph_sha256, prepared.graph_mtime_ns,
            built_at,
            len(prepared.nodes), len(prepared.links), len(prepared.unresolved), prepared.skipped_link_count,
        ),
    )
