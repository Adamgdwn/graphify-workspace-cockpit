from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from backend.services import lookup_index as index


def _node(node_id: str, label: str, source_file: str = "", line: int | None = None, **extra) -> dict:
    node = {"id": node_id, "label": label, "source_file": source_file, "file_type": "code", **extra}
    if line is not None:
        node["source_location"] = f"L{line}"
    return node


def _link(source: str, target: str, relation: str, source_file: str = "", line: int | None = None) -> dict:
    link = {
        "source": source,
        "target": target,
        "relation": relation,
        "confidence": "EXTRACTED",
        "confidence_score": 1.0,
        "source_file": source_file,
    }
    if line is not None:
        link["source_location"] = f"L{line}"
    return link


def _write_repo(root: Path, nodes: list[dict], links: list[dict], commit: str = "abc123") -> Path:
    graph_path = root / "graphify-out" / "graph.json"
    graph_path.parent.mkdir(parents=True, exist_ok=True)
    graph_path.write_text(json.dumps({
        "directed": False,
        "graph": {"schema_version": 1, "graphify_version": "0.9.124"},
        "nodes": nodes,
        "links": links,
        "built_at_commit": commit,
    }))
    return root


def _alpha_repo(root: Path) -> Path:
    """A small Python repo: two classes with __init__, a call, and an import."""
    nodes = [
        _node("svc_py", "svc.py", "app/svc.py", 1),
        _node("svc_store", "Store", "app/svc.py", 3),
        _node("svc_store_init", ".__init__()", "app/svc.py", 4),
        _node("svc_cache", "Cache", "app/svc.py", 10),
        _node("svc_cache_init", ".__init__()", "app/svc.py", 11),
        _node("svc_run_graphify_ask", "runGraphifyAsk()", "app/svc.py", 20),
        _node("requests", "requests", external=True, file_type="concept"),
        _node("basemodel", "BaseModel"),
    ]
    links = [
        _link("svc_py", "svc_store", "contains", "app/svc.py", 3),
        _link("svc_store", "svc_store_init", "method", "app/svc.py", 4),
        _link("svc_py", "svc_cache", "contains", "app/svc.py", 10),
        _link("svc_cache", "svc_cache_init", "method", "app/svc.py", 11),
        _link("svc_py", "svc_run_graphify_ask", "contains", "app/svc.py", 20),
        _link("svc_run_graphify_ask", "svc_store_init", "calls", "app/svc.py", 21),
        _link("svc_py", "requests", "imports", "app/svc.py", 1),
        _link("svc_store", "basemodel", "inherits", "app/svc.py", 3),
        _link("requests", "basemodel", "uses"),
    ]
    return _write_repo(root, nodes, links)


def _beta_repo(root: Path) -> Path:
    """A docs repo with repeated headings and no container links."""
    nodes = [
        _node("guide_md", "guide.md", "docs/guide.md", 1, file_type="document"),
        _node("guide_steps_1", "Steps", "docs/guide.md", 5, file_type="document", node_kind="heading"),
        _node("guide_steps_2", "Steps", "docs/guide.md", 30, file_type="document", node_kind="heading"),
    ]
    links = [_link("guide_md", "guide_steps_1", "references", "docs/guide.md", 5)]
    return _write_repo(root, nodes, links, commit="def456")


@pytest.fixture
def conn(tmp_path: Path):
    connection = index.connect(tmp_path / "state" / "lookup-index.sqlite3")
    yield connection
    connection.close()


def _rows(conn: sqlite3.Connection, repo: str) -> dict[str, list[tuple]]:
    repo_id = conn.execute("SELECT repo_id FROM repos WHERE name = ?", (repo,)).fetchone()[0]
    return {
        "nodes": conn.execute(
            "SELECT uid, graph_id, symbol, path, line FROM nodes WHERE repo_id = ? ORDER BY uid", (repo_id,)
        ).fetchall(),
        "links": conn.execute(
            "SELECT s.uid, d.uid, l.relation, l.line FROM links l JOIN nodes s ON s.node_id = l.src "
            "JOIN nodes d ON d.node_id = l.dst WHERE l.repo_id = ? ORDER BY 1, 2, 3", (repo_id,)
        ).fetchall(),
        "unresolved": conn.execute(
            "SELECT n.uid, u.direction, u.name, u.external, u.relation FROM unresolved u "
            "JOIN nodes n ON n.node_id = u.node_id WHERE u.repo_id = ? ORDER BY 1, 3", (repo_id,)
        ).fetchall(),
        "fts": conn.execute(
            "SELECT f.label FROM node_fts f JOIN nodes n ON n.node_id = f.rowid WHERE n.repo_id = ? ORDER BY 1",
            (repo_id,),
        ).fetchall(),
        "meta": conn.execute(
            "SELECT commit_sha, graphify_version, node_count, link_count, unresolved_count, skipped_link_count "
            "FROM repo_meta WHERE repo_id = ?", (repo_id,)
        ).fetchall(),
    }


def test_builds_index_from_two_repositories(conn, tmp_path: Path) -> None:
    alpha = index.build_repo(conn, "alpha", _alpha_repo(tmp_path / "alpha"))
    beta = index.build_repo(conn, "beta", _beta_repo(tmp_path / "beta"))

    assert (alpha.node_count, alpha.link_count, alpha.unresolved_count, alpha.skipped_link_count) == (6, 6, 2, 1)
    assert (alpha.commit_sha, alpha.graphify_version) == ("abc123", "0.9.124")
    assert (beta.node_count, beta.link_count, beta.commit_sha) == (3, 1, "def456")

    alpha_rows = _rows(conn, "alpha")
    assert alpha_rows["meta"] == [("abc123", "0.9.124", 6, 6, 2, 1)]
    assert ("alpha:app/svc.py#Store", "out", "BaseModel", 0, "inherits") in alpha_rows["unresolved"]
    assert ("alpha:app/svc.py#svc.py", "out", "requests", 1, "imports") in alpha_rows["unresolved"]
    assert [row[0] for row in _rows(conn, "beta")["nodes"]] == [
        "beta:docs/guide.md#Steps",
        "beta:docs/guide.md#Steps~2",
        "beta:docs/guide.md#guide.md",
    ]


def test_links_are_queryable_in_both_directions(conn, tmp_path: Path) -> None:
    index.build_repo(conn, "alpha", _alpha_repo(tmp_path / "alpha"))
    init_id = conn.execute("SELECT node_id FROM nodes WHERE uid = 'alpha:app/svc.py#Store.__init__()'").fetchone()[0]

    callers = conn.execute(
        "SELECT n.uid FROM links l JOIN nodes n ON n.node_id = l.src WHERE l.dst = ? AND l.relation = 'calls'",
        (init_id,),
    ).fetchall()
    callees = conn.execute(
        "SELECT n.uid FROM links l JOIN nodes n ON n.node_id = l.dst "
        "WHERE l.src = (SELECT node_id FROM nodes WHERE uid = 'alpha:app/svc.py#runGraphifyAsk()')",
    ).fetchall()

    assert callers == [("alpha:app/svc.py#runGraphifyAsk()",)]
    assert callees == [("alpha:app/svc.py#Store.__init__()",)]
    plan = " ".join(row[-1] for row in conn.execute(
        "EXPLAIN QUERY PLAN SELECT src FROM links WHERE dst = ? AND relation = 'calls'", (init_id,)
    ))
    assert "links_in" in plan


def test_repeated_names_get_container_qualified_symbols(conn, tmp_path: Path) -> None:
    index.build_repo(conn, "alpha", _alpha_repo(tmp_path / "alpha"))

    symbols = {row[1]: row[2] for row in _rows(conn, "alpha")["nodes"]}
    assert symbols["svc_store_init"] == "Store.__init__()"
    assert symbols["svc_cache_init"] == "Cache.__init__()"
    assert symbols["svc_store"] == "Store"


def test_full_text_search_matches_identifier_words(conn, tmp_path: Path) -> None:
    index.build_repo(conn, "alpha", _alpha_repo(tmp_path / "alpha"))
    index.build_repo(conn, "beta", _beta_repo(tmp_path / "beta"))

    def search(query: str) -> list[str]:
        return [row[0] for row in conn.execute(
            "SELECT n.uid FROM node_fts JOIN nodes n ON n.node_id = node_fts.rowid "
            "WHERE node_fts MATCH ? ORDER BY n.uid", (query,)
        )]

    assert search("graphify") == ["alpha:app/svc.py#runGraphifyAsk()"]
    assert search('path:"docs"') == [
        "beta:docs/guide.md#Steps",
        "beta:docs/guide.md#Steps~2",
        "beta:docs/guide.md#guide.md",
    ]


def test_rebuilding_one_repository_replaces_only_its_rows(conn, tmp_path: Path) -> None:
    alpha_root = _alpha_repo(tmp_path / "alpha")
    index.build_repo(conn, "alpha", alpha_root)
    index.build_repo(conn, "beta", _beta_repo(tmp_path / "beta"))
    beta_before = _rows(conn, "beta")

    _write_repo(
        alpha_root,
        [_node("svc_py", "svc.py", "app/svc.py", 1), _node("svc_new", "freshThing()", "app/svc.py", 2)],
        [_link("svc_py", "svc_new", "contains", "app/svc.py", 2)],
        commit="later1",
    )
    result = index.build_repo(conn, "alpha", alpha_root)

    alpha_after = _rows(conn, "alpha")
    assert (result.node_count, result.link_count, result.unresolved_count) == (2, 1, 0)
    assert [row[0] for row in alpha_after["nodes"]] == [
        "alpha:app/svc.py#freshThing()",
        "alpha:app/svc.py#svc.py",
    ]
    assert alpha_after["fts"] == [("freshThing()",), ("svc.py",)]
    assert alpha_after["unresolved"] == []
    assert alpha_after["meta"][0][0] == "later1"
    assert _rows(conn, "beta") == beta_before
    assert conn.execute("SELECT count(*) FROM node_fts").fetchone()[0] == 5


def test_failed_rebuild_rolls_back_to_previous_rows(conn, tmp_path: Path, monkeypatch) -> None:
    alpha_root = _alpha_repo(tmp_path / "alpha")
    index.build_repo(conn, "alpha", alpha_root)
    index.build_repo(conn, "beta", _beta_repo(tmp_path / "beta"))
    before = {"alpha": _rows(conn, "alpha"), "beta": _rows(conn, "beta")}

    def fail(*args, **kwargs):
        raise RuntimeError("disk full")

    monkeypatch.setattr(index, "_insert_links", fail)
    with pytest.raises(RuntimeError):
        index.build_repo(conn, "alpha", alpha_root)

    assert {"alpha": _rows(conn, "alpha"), "beta": _rows(conn, "beta")} == before
    assert not conn.in_transaction


def test_invalid_graph_is_rejected_before_writing(conn, tmp_path: Path) -> None:
    alpha_root = _alpha_repo(tmp_path / "alpha")
    index.build_repo(conn, "alpha", alpha_root)
    before = _rows(conn, "alpha")

    (alpha_root / "graphify-out" / "graph.json").write_text(json.dumps({"nodes": "not a list"}))
    with pytest.raises(index.GraphFormatError):
        index.build_repo(conn, "alpha", alpha_root)

    _write_repo(alpha_root, [_node("a", "A", "a.py"), _node("a", "B", "b.py")], [])
    with pytest.raises(index.GraphFormatError, match="duplicate node id"):
        index.build_repo(conn, "alpha", alpha_root)

    assert _rows(conn, "alpha") == before


def test_remove_repo_deletes_only_that_repository(conn, tmp_path: Path) -> None:
    index.build_repo(conn, "alpha", _alpha_repo(tmp_path / "alpha"))
    index.build_repo(conn, "beta", _beta_repo(tmp_path / "beta"))
    beta_before = _rows(conn, "beta")

    assert index.remove_repo(conn, "alpha") is True
    assert index.remove_repo(conn, "alpha") is False

    assert [row[0] for row in conn.execute("SELECT name FROM repos")] == ["beta"]
    assert conn.execute("SELECT count(*) FROM node_fts").fetchone()[0] == 3
    assert _rows(conn, "beta") == beta_before


def test_link_sorting_covers_inbound_references_and_bad_links(conn, tmp_path: Path) -> None:
    root = tmp_path / "delta"
    _write_repo(
        root,
        [_node("mod", "mod.py", "src/mod.py", 1), _node("plugin", "plugin_hook")],
        [
            _link("plugin", "mod", "calls", "src/mod.py", 7),  # unresolved caller into the repo
            _link("mod", "ghost", "calls"),  # target id not in the graph
            "not a link",
        ],
    )

    result = index.build_repo(conn, "delta", root)

    assert (result.link_count, result.unresolved_count, result.skipped_link_count) == (0, 1, 2)
    assert _rows(conn, "delta")["unresolved"] == [("delta:src/mod.py#mod.py", "in", "plugin_hook", 0, "calls")]


def test_absolute_source_paths_are_made_relative_to_the_repo(conn, tmp_path: Path) -> None:
    root = tmp_path / "gamma"
    absolute = (root / "src" / "mod.py").as_posix()
    _write_repo(root, [_node("mod", "mod.py", absolute, 1)], [])

    index.build_repo(conn, "gamma", root)

    assert _rows(conn, "gamma")["nodes"][0][0] == "gamma:src/mod.py#mod.py"


def test_schema_version_change_rebuilds_the_index(tmp_path: Path) -> None:
    db_path = tmp_path / "state" / "lookup-index.sqlite3"
    conn = index.connect(db_path)
    index.build_repo(conn, "beta", _beta_repo(tmp_path / "beta"))
    conn.execute("UPDATE schema_info SET value = '0' WHERE key = 'schema_version'")
    conn.close()

    reopened = index.connect(db_path)
    try:
        assert reopened.execute("SELECT count(*) FROM repos").fetchone()[0] == 0
        assert reopened.execute("SELECT value FROM schema_info").fetchone()[0] == str(index.SCHEMA_VERSION)
    finally:
        reopened.close()


def test_refuses_index_inside_synced_folder(tmp_path: Path, monkeypatch) -> None:
    synced = tmp_path / "SyncedRoot"
    monkeypatch.setenv("OneDrive", str(synced))

    with pytest.raises(index.SyncedLocationError):
        index.connect(synced / "state" / "lookup-index.sqlite3")
    with pytest.raises(index.SyncedLocationError):
        index.connect(tmp_path / "Dropbox" / "lookup-index.sqlite3")
    assert not (synced / "state").exists()
    assert index.synced_root(tmp_path / "plain" / "lookup-index.sqlite3") is None


def test_label_words_split_identifiers() -> None:
    assert index._label_words("runGraphifyAsk()") == ["run", "graphify", "ask"]
    assert index._label_words("HTTPServer_config") == ["http", "server", "config"]
    assert index.mint_uid("repo", "a/b.py", "C.d()") == "repo:a/b.py#C.d()"
