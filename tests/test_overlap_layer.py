"""Overlap findings as Overview lines: aggregation, the location grouping and GET /graph/overlap-layer."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

import backend.main as main
from backend.services import findings as fs
from backend.services import lookup_index as index
from backend.services.overlap_layer import overlap_layer
from lookup_fixtures import build_index


def _finding(fingerprint: str, score: float, *locations: tuple[str, str], method: str = "exact_file") -> dict:
    return {"fingerprint": fingerprint, "method": method, "score": score,
            "locations": [{"repo": repo, "path": path} for repo, path in locations]}


def test_layer_sums_scores_per_pair_of_groups_and_keeps_outside_repositories_as_ghosts() -> None:
    groups = {("alpha", "docs/a.md"): "docs", ("alpha", "app/x.py"): "app", ("alpha", "app/y.py"): "app"}
    findings = [
        _finding("f1", 1.0, ("alpha", "docs/a.md"), ("beta", "docs/a.md")),
        _finding("f2", 0.5, ("alpha", "docs/a.md"), ("alpha", "app/x.py"), method="near_duplicate"),
        _finding("f3", 0.25, ("alpha", "docs/a.md"), ("alpha", "app/y.py"), ("gamma", "z.md"), ("beta", "q.md")),
        _finding("f4", 0.6, ("alpha", "app/x.py"), ("alpha", "app/y.py"), method="token_clone"),
        _finding("f5", 1.0, ("beta", "b.md"), ("gamma", "c.md")),  # nothing on the map
        _finding("skip", 1.0, ("alpha", "docs/a.md"), ("alpha", "app/x.py")),
    ]

    layer = overlap_layer(findings, lambda repo, path: groups.get((repo, path)), include=lambda f: f["fingerprint"] != "skip")

    lines = {(line["source"], line["target"]): line for line in layer["lines"]}
    assert set(lines) == {("docs", "outside:beta"), ("app", "docs"), ("app", "outside:beta"), ("app", "outside:gamma"),
                          ("docs", "outside:gamma")}  # never ghost to ghost
    assert lines[("docs", "outside:beta")]["count"] == 2 and lines[("docs", "outside:beta")]["weight"] == 1.25
    assert lines[("app", "docs")]["methods"] == {"near_duplicate": 1, "exact_file": 1}
    assert lines[("app", "docs")]["fingerprints"] == ["f2", "f3"]
    assert layer["lines"][0]["source"] == "docs" and layer["lines"][0]["target"] == "outside:beta"  # heaviest first
    assert layer["inside"] == {"app": {"count": 1, "weight": 0.6, "methods": {"token_clone": 1}, "fingerprints": ["f4"]}}
    assert layer["ghosts"] == [{"id": "outside:beta", "label": "beta"}, {"id": "outside:gamma", "label": "gamma"}]
    assert layer["shown_findings"] == 4


def _node(node_id: str, root: Path, source_file: str) -> dict:
    return {"id": node_id, "label": Path(source_file).name, "source_file": source_file, "source_root": str(root),
            "source_root_name": root.name, "repo_project_name": root.name, "signal_tier": "important",
            "importance_tier": "important"}


def _client(monkeypatch, tmp_path: Path, graph: dict) -> TestClient:
    graph_path = tmp_path / "graph.json"
    graph_path.write_text(json.dumps(graph))
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"graph_path": str(graph_path)}))
    for name, value in {
        "SETTINGS_FILE": settings, "DEFAULT_GRAPH": str(graph_path), "WORKSPACE_SCOPE_FILE": tmp_path / "no-scope.json",
        "SCAN_DIRS_FILE": tmp_path / "no-scan-dirs.json", "CLUSTER_SELECTION_FILE": tmp_path / "no-selection.json",
        "OVERLAP_STATUS_FILE": tmp_path / "overlap-status.json", "_REPO_ROOT": tmp_path, "_graph_cache": None,
        "_summary_cache": {}, "API_KEY": "",
    }.items():
        monkeypatch.setattr(main, name, value)
    return TestClient(main.app)


def test_overlap_layer_route_groups_locations_like_the_overview(monkeypatch, tmp_path: Path) -> None:
    alpha = tmp_path / "code" / "alpha"
    client = _client(monkeypatch, tmp_path, {"nodes": [
        _node("a-std", alpha, "docs/standard.md"), _node("a-svc", alpha, "app/svc.py"), _node("a-api", alpha, "app/api.py"),
    ], "links": []})
    monkeypatch.setattr(main, "LOOKUP_INDEX_FILE", tmp_path / "missing.sqlite3")
    assert client.get("/graph/overlap-layer").json()["status"] == "not_indexed"

    db_path = build_index(tmp_path / "lookup")
    found = [
        fs.Finding("overlap", "exact_file", "exact_file:1",
                   (fs.Location("alpha", "docs/standard.md"), fs.Location("beta", "docs/standard.md")), 1.0, "Keep one.", "copy"),
        fs.Finding("overlap", "near_duplicate", "near:2",
                   (fs.Location("alpha", "docs/standard.md"), fs.Location("alpha", "app/svc.py")), 0.5, "Merge.", "near"),
        fs.Finding("overlap", "token_clone", "clone:3",
                   (fs.Location("alpha", "app/svc.py", 1, 9), fs.Location("alpha", "app/api.py", 1, 9)), 0.6, "Extract.", "clone"),
        fs.Finding("overlap", "near_duplicate", "dismissed:4",
                   (fs.Location("alpha", "docs/standard.md"), fs.Location("alpha", "app/api.py")), 0.9, "Merge.", "near"),
    ]
    writer = index.connect(db_path)
    fs.write_findings(writer, fs.ScanResult(tuple(found), {}, 4, 0, (), "2026-12-02T12:00:00+00:00"))
    writer.close()
    monkeypatch.setattr(main, "LOOKUP_INDEX_FILE", db_path)
    (tmp_path / "overlap-status.json").write_text(json.dumps({"dismissed:4": {"status": "dismissed"}}))

    groups = {node["label"]: node["id"] for node in client.get("/graph/summary").json()["nodes"]}
    layer = client.get("/graph/overlap-layer").json()

    assert groups == {"docs": "docs", "app": "app"}  # one repository: its top folders are the groups
    assert [(line["source"], line["target"], line["weight"]) for line in layer["lines"]] == [
        ("docs", "outside:beta", 1.0), ("app", "docs", 0.5)]
    assert layer["inside"]["app"]["fingerprints"] == ["clone:3"]
    assert layer["ghosts"] == [{"id": "outside:beta", "label": "beta"}]
    assert layer["shown_findings"] == 3


def test_a_rootless_one_repository_graph_takes_its_name_from_the_generated_scope(monkeypatch, tmp_path: Path) -> None:
    graph = {
        "_meta": {"workspace_scope": {"included_paths": [str(tmp_path / "code" / "alpha")]}},
        "nodes": [{"id": n, "label": n, "source_file": f, "signal_tier": "important", "importance_tier": "important"}
                  for n, f in (("std", "docs/standard.md"), ("svc", "app/svc.py"))],
        "links": [],
    }
    _client(monkeypatch, tmp_path, graph)
    tiered, index_graph = main._evidence_graph()

    group_of = main._location_grouper(tiered, index_graph, None)

    assert group_of("alpha", "docs/other.md") == "docs"
    assert group_of("beta", "docs/standard.md") is None
