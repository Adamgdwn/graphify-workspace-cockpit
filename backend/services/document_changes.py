"""Read the last completed document comparison and its current catalog evidence."""

from contextlib import closing
from pathlib import Path
import sqlite3

from pydantic import ValidationError

from .business_documents import listing_path
from .document_evidence import Catalog, Trail


def example_index(index_file: Path) -> Path:
    return index_file.parent / "document-change-example" / index_file.name


def _connections(trail: Trail | None, handle: str) -> list[dict]:
    if trail is None:
        return []
    focus = next(node.id for node in trail.nodes if node.document == handle)
    titles = {node.id: node.title for node in trail.nodes}
    return [
        {"status": edge.status, "label": edge.label, "evidence": edge.evidence,
         "target": titles[edge.target if edge.source == focus else edge.source]}
        for edge in trail.edges if focus in (edge.source, edge.target)
    ]


def change_report(index_file: Path, query: str, offset: int, limit: int) -> dict:
    path = listing_path(index_file)
    report = {"roots": [], "counts": {}, "total": 0, "items": [], "catalog_available": True}
    if not path.is_file():
        return report
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as conn:
        conn.execute("BEGIN")
        upgraded = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='comparison_roots'").fetchone()
        roots = conn.execute(
            "SELECT root, scanned_at, previous_scan, scope_key IS NULL FROM listed_roots LEFT JOIN comparison_roots USING(root) ORDER BY root"
            if upgraded else "SELECT root, scanned_at, NULL, 1 FROM listed_roots ORDER BY root"
        )
        report["roots"] = [{"label": root, "current": current, "previous": previous,
                            "legacy": bool(legacy)} for root, current, previous, legacy in roots]
        if not upgraded:
            return report
        match = " FROM scan_changes WHERE instr(lower(root || ':' || path), lower(?)) > 0"
        report["counts"] = {f"{kind}_{change}": count for kind, change, count in conn.execute(
            "SELECT kind, change, count(*)" + match + " GROUP BY kind, change", (query,)
        )}
        report["total"] = sum(report["counts"].values())
        rows = conn.execute("SELECT root, path, kind, change" + match +
                            " ORDER BY root, path COLLATE NOCASE, path, kind LIMIT ? OFFSET ?",
                            (query, limit, offset)).fetchall()
    try:
        trails = Catalog.load(index_file).trails_by_document() if rows else {}
    except (OSError, ValidationError):
        trails = {}
        report["catalog_available"] = False
    for root, path, kind, change in rows:
        handle = f"{root}:{path}"
        edges = _connections(trails.get(handle), handle) if kind == "document" else []
        report["items"].append({"root": root, "path": path, "kind": kind, "change": change, "connections": edges})
    return report
