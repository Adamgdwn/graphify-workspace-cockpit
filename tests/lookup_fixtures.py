"""Small two-repository graphs shared by the lookup query and surface tests."""

from __future__ import annotations

import json
from pathlib import Path

from backend.services import lookup_index as index


def node(node_id: str, label: str, source_file: str = "", line: int | None = None, **extra) -> dict:
    node = {"id": node_id, "label": label, "source_file": source_file, "file_type": "code", **extra}
    if line is not None:
        node["source_location"] = f"L{line}"
    return node


def link(source: str, target: str, relation: str, confidence: str = "EXTRACTED", score: float = 1.0) -> dict:
    return {"source": source, "target": target, "relation": relation, "confidence": confidence,
            "confidence_score": score}


def write_repo(root: Path, nodes: list[dict], links: list[dict], commit: str) -> Path:
    graph_path = root / "graphify-out" / "graph.json"
    graph_path.parent.mkdir(parents=True, exist_ok=True)
    graph_path.write_text(json.dumps({
        "graph": {"graphify_version": "0.9.124"},
        "nodes": nodes,
        "links": links,
        "built_at_commit": commit,
    }))
    git = root / ".git"
    (git / "refs" / "heads").mkdir(parents=True, exist_ok=True)
    (git / "HEAD").write_text("ref: refs/heads/main\n")
    (git / "refs" / "heads" / "main").write_text(commit + "\n")
    return root


def alpha_repo(root: Path) -> Path:
    """Python code: a handler calls run_query, which calls helper and Store.__init__."""
    doc = {"file_type": "document"}
    heading = {"file_type": "document", "node_kind": "heading"}
    nodes = [
        node("svc", "svc.py", "app/svc.py", 1),
        node("store", "Store", "app/svc.py", 3),
        node("store_init", ".__init__()", "app/svc.py", 4),
        node("run_query", "run_query()", "app/svc.py", 20),
        node("why", "Run a query against the store.", "app/svc.py", 21, file_type="rationale"),
        node("helper", "helper()", "app/svc.py", 30),
        node("api", "api.py", "app/api.py", 1),
        node("handler", "handler()", "app/api.py", 5),
        node("limit_a", "LIMIT", "app/api.py", 9),
        node("timeout_a", "TIMEOUT", "app/api.py", 9),
        node("test_file", "test_svc.py", "tests/test_svc.py", 1),
        node("test_run", "test_run_query()", "tests/test_svc.py", 3),
        node("std", "standard.md", "docs/standard.md", 1, **doc),
        node("std_a", "Scope", "docs/standard.md", 3, **heading),
        node("std_b", "Rules", "docs/standard.md", 5, **heading),
        node("std_c", "Evidence", "docs/standard.md", 7, **heading),
        node("other", "other.md", "docs/other.md", 1, **doc),
        node("other_a", "Scope", "docs/other.md", 3, **heading),
        node("other_b", "Rules", "docs/other.md", 5, **heading),
        node("requests", "requests", external=True, file_type="concept"),
        node("basemodel", "BaseModel"),
    ]
    links = [
        link("svc", "store", "contains"), link("store", "store_init", "method"),
        link("svc", "run_query", "contains"), link("svc", "helper", "contains"),
        link("api", "handler", "contains"), link("test_file", "test_run", "contains"),
        link("why", "run_query", "rationale_for"),
        link("handler", "run_query", "calls"),
        link("run_query", "helper", "calls"),
        link("run_query", "store_init", "calls", "INFERRED", 0.8),
        link("test_run", "run_query", "calls"),
        link("api", "svc", "imports_from"),
        link("svc", "requests", "imports"),
        link("store", "basemodel", "inherits"),
        link("std", "std_a", "contains"), link("std", "std_b", "contains"), link("std", "std_c", "contains"),
    ]
    (root / "docs").mkdir(parents=True, exist_ok=True)
    (root / "docs" / "notes.md").write_text("not in the graph")
    return write_repo(root, nodes, links, commit="a" * 40)


def beta_repo(root: Path) -> Path:
    """Another repo: calls run_query by name, has its own helper, and a copied standard."""
    heading = {"file_type": "document", "node_kind": "heading"}
    nodes = [
        node("client", "client.py", "tools/client.py", 1),
        node("call_alpha", "call_alpha()", "tools/client.py", 4),
        node("helper", "helper()", "tools/client.py", 9),
        node("run_query_ref", "run_query"),
        node("std", "standard.md", "docs/standard.md", 1, file_type="document"),
        node("std_c", "Evidence", "docs/standard.md", 2, **heading),
        node("std_a", "Scope", "docs/standard.md", 4, **heading),
        node("std_b", "Rules", "docs/standard.md", 6, **heading),
    ]
    links = [
        link("client", "call_alpha", "contains"), link("client", "helper", "contains"),
        link("call_alpha", "run_query_ref", "calls"),
    ]
    return write_repo(root, nodes, links, commit="b" * 40)


def build_index(tmp_path: Path) -> Path:
    """Index both repositories into a fresh file and return its path."""
    db_path = tmp_path / "state" / "lookup-index.sqlite3"
    writer = index.connect(db_path)
    index.build_repo(writer, "alpha", alpha_repo(tmp_path / "alpha"))
    index.build_repo(writer, "beta", beta_repo(tmp_path / "beta"))
    writer.close()
    return db_path
