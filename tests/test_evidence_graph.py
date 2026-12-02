"""Scoped Evidence reads: the graph module, and the /graph/evidence, /graph/search and /graph/node routes."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

import backend.main as main
from backend.services.evidence_graph import EvidenceGraph


def _graph(*links: tuple[str, str]) -> EvidenceGraph:
    ids = sorted({end for link in links for end in link} | {"lonely"})
    nodes = [{"id": node_id, "label": node_id, "source_file": f"src/{node_id}.py"} for node_id in ids]
    return EvidenceGraph(nodes, [{"source": s, "target": t, "relation": "calls"} for s, t in links])


def test_neighbourhood_walks_nearest_first_and_reports_truncation() -> None:
    graph = _graph(("a", "b"), ("b", "c"), ("c", "d"), ("a", "e"), ("a", "b"))
    everything = lambda node: True  # noqa: E731

    assert graph.neighbourhood("a", depth=1, allowed=everything, limit=50) == (["a", "b", "e"], False)
    assert graph.neighbourhood("a", depth=2, allowed=everything, limit=50) == (["a", "b", "e", "c"], False)
    assert graph.neighbourhood("a", depth=2, allowed=everything, limit=2) == (["a", "b"], True)
    # A disallowed node is neither shown nor walked through; the centre always is.
    assert graph.neighbourhood("a", depth=2, allowed=lambda n: n["id"] not in {"a", "b"}, limit=50) == (["a", "e"], False)
    assert len(graph.edges) == 4  # the repeated a->b link is drawn once
    assert {(e.source, e.target) for e in graph.edges_among({"a", "b", "c"})} == {("a", "b"), ("b", "c")}


def test_search_ranks_exact_then_prefix_then_path_and_prefers_default_nodes() -> None:
    nodes = [
        {"id": "n1", "label": "worker_pool", "source_file": "src/pool.py"},
        {"id": "n2", "label": "worker", "source_file": "src/worker.py"},
        {"id": "n3", "label": "run", "source_file": "src/worker/run.py"},
        {"id": "n4", "label": "worker_hidden", "source_file": "gen/worker.py", "hidden": True},
        {"id": "n5", "label": "worker_x", "source_file": "src/x.py"},
    ]
    graph = EvidenceGraph(nodes, [])
    matches = graph.search("Worker", allowed=lambda n: True, preferred=lambda n: not n.get("hidden"), limit=10)

    assert [m.node["id"] for m in matches] == ["n2", "n5", "n1", "n4", "n3"]
    assert [m.exact for m in matches] == [True, False, False, False, False]
    assert graph.search("   ", allowed=lambda n: True, preferred=lambda n: True, limit=10) == []
    assert [m.node["id"] for m in graph.search("src run", allowed=lambda n: True, preferred=lambda n: True, limit=10)] == ["n3"]


def _client(monkeypatch, tmp_path: Path, graph: dict) -> TestClient:
    path = tmp_path / "graph.json"
    path.write_text(json.dumps(graph))
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"graph_path": str(path)}))
    monkeypatch.setattr(main, "SETTINGS_FILE", settings)
    monkeypatch.setattr(main, "DEFAULT_GRAPH", str(path))
    monkeypatch.setattr(main, "WORKSPACE_SCOPE_FILE", tmp_path / "missing-scope.json")
    monkeypatch.setattr(main, "SCAN_DIRS_FILE", tmp_path / "missing-scan-dirs.json")
    monkeypatch.setattr(main, "CLUSTER_SELECTION_FILE", tmp_path / "missing-selection.json")
    monkeypatch.setattr(main, "DECISIONS_FILE", tmp_path / "missing-decisions.json")
    monkeypatch.setattr(main, "RECOMMENDATIONS_DIR", tmp_path / "recommendations")
    monkeypatch.setattr(main, "ACTION_QUEUE_DIR", tmp_path / "actions")
    monkeypatch.setattr(main, "_REPO_ROOT", tmp_path)
    monkeypatch.setattr(main, "_graph_cache", None)
    monkeypatch.setattr(main, "_summary_cache", {})
    monkeypatch.setattr(main, "API_KEY", "")
    return TestClient(main.app)


def _repo_node(node_id: str, repo: Path, source_file: str, file_type: str = "code") -> dict:
    return {
        "id": node_id,
        "label": Path(source_file).name,
        "source_file": source_file,
        "source_location": "L1",
        "file_type": file_type,
        "source_root": str(repo),
        "source_root_name": repo.name,
        "repo_project_name": repo.name,
        "signal_tier": "important",
        "importance_tier": "important",
    }


def _two_repos(tmp_path: Path) -> tuple[dict, Path, Path]:
    app_a, app_b = tmp_path / "code" / "app-a", tmp_path / "code" / "app-b"
    (app_a / "src").mkdir(parents=True)
    (app_a / "src" / "users.py").write_text("def list_users():\n    return []\n")
    graph = {
        "nodes": [
            _repo_node("a-readme", app_a, "README.md", "document"),
            _repo_node("a-users", app_a, "src/users.py"),
            _repo_node("a-db", app_a, "src/db.py"),
            _repo_node("b-readme", app_b, "README.md", "document"),
            _repo_node("b-client", app_b, "src/client.py"),
            {**_repo_node("b-secret", app_b, "deploy/.env"), "signal_tier": "excluded"},
        ],
        "links": [
            {"source": "a-readme", "target": "a-users", "relation": "documents"},
            {"source": "a-users", "target": "a-db", "relation": "imports"},
            {"source": "b-client", "target": "a-users", "relation": "calls"},
            {"source": "b-readme", "target": "b-client", "relation": "documents"},
        ],
    }
    return graph, app_a, app_b


def test_evidence_opens_one_overview_group_with_its_internal_links(monkeypatch, tmp_path: Path) -> None:
    graph, app_a, _ = _two_repos(tmp_path)
    client = _client(monkeypatch, tmp_path, graph)
    groups = {node["label"]: node["id"] for node in client.get("/graph/summary").json()["nodes"]}

    body = client.get("/graph/evidence", params={"group": groups["app-a"]}).json()

    assert body["scope"] == {"kind": "group", "project": None, "group": str(app_a), "label": "app-a"}
    assert [node["id"] for node in body["nodes"]] == ["a-readme", "a-users", "a-db"]
    assert {(e["source"], e["target"]) for e in body["edges"]} == {("a-readme", "a-users"), ("a-users", "a-db")}
    assert "source_excerpt" not in body["nodes"][0] and "purpose" not in body["nodes"][0]

    # A drilled-in level: groups are the repository's top folders, as Overview shows them.
    modules = {node["label"]: node["id"] for node in client.get("/graph/summary", params={"project": str(app_a)}).json()["nodes"]}
    src = client.get("/graph/evidence", params={"project": str(app_a), "group": modules["src"]}).json()
    assert [node["id"] for node in src["nodes"]] == ["a-users", "a-db"]


def test_evidence_neighbourhood_and_search_find_a_node_across_repositories(monkeypatch, tmp_path: Path) -> None:
    graph, _, _ = _two_repos(tmp_path)
    client = _client(monkeypatch, tmp_path, graph)

    found = client.get("/graph/search", params={"q": "users.py"}).json()["results"]
    assert [(r["id"], r["exact"], r["repo"], r["relative_path"]) for r in found] == [("a-users", True, "app-a", "src/users.py")]
    assert client.get("/graph/search", params={"q": ".env"}).json()["results"] == []  # excluded nodes are never found

    body = client.get("/graph/evidence", params={"node_id": "a-users"}).json()
    assert body["scope"] == {"kind": "neighbourhood", "node_id": "a-users", "label": "users.py", "depth": 1}
    assert [node["id"] for node in body["nodes"]] == ["a-users", "a-readme", "a-db", "b-client"]
    assert body["truncated"] is False
    two_hops = client.get("/graph/evidence", params={"node_id": "a-users", "depth": 5}).json()
    assert two_hops["scope"]["depth"] == 2 and "b-readme" in {node["id"] for node in two_hops["nodes"]}

    assert client.get("/graph/evidence", params={"node_id": "missing"}).status_code == 404


def test_graph_node_returns_excerpt_and_purpose_and_hides_excluded_nodes(monkeypatch, tmp_path: Path) -> None:
    graph, app_a, _ = _two_repos(tmp_path)
    client = _client(monkeypatch, tmp_path, graph)

    detail = client.get("/graph/node", params={"node_id": "a-users"}).json()

    assert detail["source_excerpt"]["lines"] == ["def list_users():", "    return []"]
    assert detail["purpose"] == "users.py appears to be a code symbol in src/users.py; the source nearby starts with: def list_users():."
    assert detail["source_root"] == str(app_a.resolve())
    assert detail["decision_overlay"]["decision_count"] == 0
    assert client.get("/graph/node", params={"node_id": "b-secret"}).status_code == 404
    assert client.get("/graph/node", params={"node_id": "missing"}).status_code == 404


def test_decision_packet_evidence_reads_detail_for_the_named_nodes_only(monkeypatch, tmp_path: Path) -> None:
    graph, _, _ = _two_repos(tmp_path)
    _client(monkeypatch, tmp_path, graph)

    picked = main._packet_evidence_nodes({"evidence": ["a-users", "README.md -> b-secret", "nothing"]})

    assert [node["id"] for node in picked] == ["a-users", "a-readme"]
    assert picked[0]["purpose"].startswith("users.py appears to be a code symbol")
