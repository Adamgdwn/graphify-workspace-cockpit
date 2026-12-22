"""The 3D map's server side: positions, the outside ring and search locating.

Synthetic graphs and names only.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from fastapi.testclient import TestClient

from backend import main
from backend.services.map_space import LayoutStore, layout_positions, map_overlaps, outside_points, point_holding


def _length(position) -> float:
    return math.sqrt(sum(c * c for c in position))


def _write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def test_layout_is_repeatable_and_puts_unlinked_points_on_the_shell() -> None:
    ids = ["a", "b", "c", "d", "lonely"]
    edges = [
        {"source": "a", "target": "b", "weight": 40},
        {"source": "b", "target": "c", "weight": 5},
        {"source": "c", "target": "d", "weight": 5},
    ]

    first = layout_positions(ids, edges)

    assert first == layout_positions(list(reversed(ids)), edges)
    assert set(first) == set(ids)
    assert all(_length(p) <= 1.0501 for p in first.values())
    assert math.isclose(_length(first["lonely"]), 1.05, abs_tol=1e-3)
    assert max(_length(first[name]) for name in "abcd") <= 0.7 * 1.35 + 1e-3


def test_layout_handles_one_point_and_no_links() -> None:
    assert layout_positions(["only"], []) == {"only": (0.0, 0.0, 0.0)}
    spread = layout_positions(["x", "y", "z"], [])
    assert len({tuple(p) for p in spread.values()}) == 3


def test_layout_store_keeps_a_layout_until_the_points_change(tmp_path: Path) -> None:
    store = LayoutStore(tmp_path / "map-layout.json", _write_json)
    edges = [{"source": "a", "target": "b", "weight": 3}]

    positions, kept = store.get_or_make(["a", "b"], edges)
    again, kept_again = store.get_or_make(["a", "b"], edges)
    _, kept_changed = store.get_or_make(["a", "b", "c"], edges)

    assert kept is False and kept_again is True and kept_changed is False
    assert again == positions


def test_outside_points_merge_by_target_and_start_at_the_matching_point() -> None:
    outside = {
        "projects": [
            {
                "name": "Bridge Tool",
                "connections": [
                    {"kind": "machine", "target": "Mac", "direction": "mentions", "mentions": 2, "files": 1,
                     "evidence": [{"file": "README.md", "line": 2}]},
                    {"kind": "project", "target": "Site Builder", "direction": "mentioned_by", "mentions": 5,
                     "files": 2, "evidence": [{"file": f"d{i}.md", "line": i} for i in range(12)]},
                ],
                "hidden_archive": {"connections": 1, "mentions": 4},
                "errors": [],
            },
            {
                "name": "Notes",
                "connections": [{"kind": "machine", "target": "Mac", "direction": "mentions", "mentions": 1, "files": 1}],
                "hidden_archive": {"connections": 0, "mentions": 0},
                "errors": [{"project": "Notes", "error": "timeout"}],
            },
        ],
        "not_git": [],
    }

    result = outside_points(outside, {"repo-1": "bridge tool"})

    assert [p["label"] for p in result["points"]] == ["Site Builder", "Mac"]  # projects first
    mac = result["points"][1]
    assert mac["mentions"] == 3
    assert [link["from"] for link in mac["links"]] == ["repo-1", None]
    assert len(result["points"][0]["links"][0]["evidence"]) == 10
    assert all(math.isclose(math.hypot(p["position"][0], p["position"][2]), 1.6, abs_tol=1e-3) for p in result["points"])
    assert result["hidden_archive"] == {"connections": 1, "mentions": 4}
    assert result["errors"] == [{"project": "Notes", "error": "timeout"}]


def test_a_one_folder_map_starts_each_outside_link_at_the_part_that_makes_it() -> None:
    # The map shows the parts of one chosen folder, so no point is the folder itself.
    outside = {"projects": [{"name": "01. Bridge Tool", "connections": [
        {"kind": "project", "target": "Site Builder", "direction": "mentions", "mentions": 6, "files": 4,
         "by_folder": {"": {"mentions": 1, "files": 1}, "docs": {"mentions": 4, "files": 2},
                       "tmp": {"mentions": 1, "files": 1}},
         "evidence": [{"file": "README.md", "line": 3}, {"file": "docs/a.md", "line": 1},
                      {"file": "docs/b.md", "line": 9}, {"file": "tmp/x.md", "line": 2}]},
        {"kind": "project", "target": "Site Builder", "direction": "mentioned_by", "mentions": 2, "files": 1,
         "evidence": [{"file": "links.md", "line": 1, "project": "Site Builder"}]},
        {"kind": "machine", "target": "Mac", "direction": "mentions", "mentions": 1, "files": 1,
         "by_folder": {"docs": {"mentions": 1, "files": 1}}, "evidence": [{"file": "docs/a.md", "line": 4}]},
    ]}]}
    labels = {"docs": "docs", "app": "app", "__workspace_docs__": "Workspace Docs"}

    result = outside_points(outside, labels)

    site = next(p for p in result["points"] if p["label"] == "Site Builder")
    assert site["mentions"] == 8
    links = [(link["from"], link["direction"], link["mentions"], link["files"]) for link in site["links"]]
    # A part the map does not show ("tmp") and a mention of the whole folder start at the centre (None).
    assert links == [
        ("docs", "mentions", 4, 2),
        ("__workspace_docs__", "mentions", 1, 1),
        (None, "mentions", 1, 1),
        (None, "mentioned_by", 2, 1),
    ]
    assert [item["file"] for item in site["links"][0]["evidence"]] == ["docs/a.md", "docs/b.md"]
    mac = next(p for p in result["points"] if p["label"] == "Mac")
    assert [(link["from"], link["mentions"]) for link in mac["links"]] == [("docs", 1)]


def test_outside_points_count_this_machine_instead_of_drawing_it() -> None:
    outside = {"projects": [{"name": "Bridge Tool", "connections": [
        {"kind": "machine", "target": "Windows", "direction": "mentions", "mentions": 7, "files": 3},
        {"kind": "machine", "target": "Mac", "direction": "mentions", "mentions": 2, "files": 1},
    ]}]}

    on_windows = outside_points(outside, {}, "Windows")
    unknown = outside_points(outside, {})

    assert [p["label"] for p in on_windows["points"]] == ["Mac"]
    assert on_windows["this_machine"] == {"label": "Windows", "mentions": 7, "files": 3}
    assert [p["label"] for p in unknown["points"]] == ["Windows", "Mac"]
    assert unknown["this_machine"] is None


def test_a_chosen_folder_named_by_another_is_a_link_between_them_not_an_outside_point() -> None:
    outside = {"projects": [
        {"name": "Bridge Tool", "connections": [
            {"kind": "project", "target": "Site Builder", "direction": "mentions", "mentions": 4, "files": 2,
             "evidence": [{"file": "README.md", "line": 3}]},
            {"kind": "project", "target": "Far Away", "direction": "mentions", "mentions": 1, "files": 1},
        ]},
        {"name": "Site Builder", "connections": [
            {"kind": "project", "target": "Bridge Tool", "direction": "mentioned_by", "mentions": 4, "files": 2},
        ]},
    ]}

    result = outside_points(outside, {"p-bridge": "Bridge Tool", "p-site": "Site Builder"})

    assert [p["label"] for p in result["points"]] == ["Far Away"]
    assert len(result["between"]) == 1
    link = result["between"][0]
    assert (link["source"], link["target"], link["mentions"], link["files"]) == ("p-bridge", "p-site", 4, 2)
    assert link["evidence"] == [{"file": "README.md", "line": 3}]


def _graph(tmp_path: Path) -> Path:
    app_a = tmp_path / "code" / "app-a"
    app_b = tmp_path / "code" / "app-b"
    nodes = [
        {"id": "a-readme", "label": "README", "source_file": "README.md", "file_type": "document",
         "source_root": str(app_a), "source_root_name": "app-a", "repo_project_name": "app-a"},
        {"id": "a-route", "label": "routes", "source_file": "src/routes.py", "file_type": "code",
         "source_root": str(app_a), "source_root_name": "app-a", "repo_project_name": "app-a"},
        {"id": "b-config", "label": "config", "source_file": "backend/config.py", "file_type": "code",
         "source_root": str(app_b), "source_root_name": "app-b", "repo_project_name": "app-b"},
        {"id": "b-helper", "label": "helper", "source_file": "backend/helper.py", "file_type": "code",
         "source_root": str(app_b), "source_root_name": "app-b", "repo_project_name": "app-b"},
    ]
    links = [{"source": "a-route", "target": "b-config", "relation": "imports"} for _ in range(1)]
    links += [{"source": "a-readme", "target": "b-config", "relation": "references"}]
    path = tmp_path / "workspace-graph.json"
    path.write_text(json.dumps({"nodes": nodes, "links": links}), encoding="utf-8")
    return path


def _client(monkeypatch, tmp_path: Path) -> TestClient:
    graph = _graph(tmp_path)
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"graph_path": str(graph)}), encoding="utf-8")
    monkeypatch.setattr(main, "SETTINGS_FILE", settings)
    monkeypatch.setattr(main, "DEFAULT_GRAPH", str(graph))
    monkeypatch.setattr(main, "WORKSPACE_SCOPE_FILE", tmp_path / "missing-scope.json")
    monkeypatch.setattr(main, "SCAN_DIRS_FILE", tmp_path / "missing-scan-dirs.json")
    monkeypatch.setattr(main, "LOOKUP_INDEX_FILE", tmp_path / "state" / "lookup-index.sqlite3")
    monkeypatch.setattr(main, "MAP_LAYOUT_FILE", tmp_path / "state" / "map-layout.json")
    monkeypatch.setattr(main, "_graph_cache", None)
    monkeypatch.setattr(main, "_summary_cache", {})
    monkeypatch.setattr(main, "API_KEY", "")
    return TestClient(main.app)


def test_map_space_endpoint_returns_positioned_points_and_keeps_the_layout(monkeypatch, tmp_path: Path) -> None:
    client = _client(monkeypatch, tmp_path)

    top = client.get("/map/space").json()

    assert top["level"] == "top"
    assert {p["label"] for p in top["points"]} == {"app-a", "app-b"}
    assert all(len(p["position"]) == 3 for p in top["points"])
    assert all({"items", "key", "hidden", "can_open"} <= set(p) for p in top["points"])
    assert top["layout_kept"] is False
    assert client.get("/map/space").json()["layout_kept"] is True
    assert (tmp_path / "state" / "map-layout.json").exists()

    app_b = next(p["id"] for p in top["points"] if p["label"] == "app-b")
    inner = client.get("/map/space", params={"folder": app_b}).json()
    assert inner["level"] == "project"
    assert inner["folder"] == app_b
    assert inner["points"]


def test_map_locate_names_the_points_that_hold_a_node(monkeypatch, tmp_path: Path) -> None:
    client = _client(monkeypatch, tmp_path)
    top = {p["label"]: p["id"] for p in client.get("/map/space").json()["points"]}

    found = client.get("/map/locate", params={"node_id": "b-helper"}).json()

    assert found["top"] == top["app-b"]
    inner_ids = {p["id"] for p in client.get("/map/space", params={"folder": found["top"], "include_hidden": found["hidden"]}).json()["points"]}
    assert found["inner"] in inner_ids
    assert client.get("/map/locate", params={"node_id": "missing"}).status_code == 404


def test_map_about_explains_a_link_a_point_and_an_item(monkeypatch, tmp_path: Path) -> None:
    client = _client(monkeypatch, tmp_path)
    monkeypatch.setattr(main, "_evidence_cache", None)
    monkeypatch.setattr(main, "LOOKUP_INDEX_FILE", tmp_path / "missing-index.sqlite3")
    top = {p["label"]: p["id"] for p in client.get("/map/space").json()["points"]}

    link = client.get("/map/about", params={"source": top["app-a"], "target": top["app-b"]}).json()
    assert link["kind"] == "link"
    assert link["count"] == 2
    assert {r["relation"] for r in link["a_to_b"]["relations"]} == {"imports", "references"}
    assert link["b_to_a"]["count"] == 0

    point = client.get("/map/about", params={"point": top["app-b"]}).json()
    assert [(p["label"], p["count"]) for p in point["used_by"]] == [("app-a", 2)]
    assert point["most_used"][0]["label"] == "config"
    assert point["overlaps"] == {"count": 0, "inside": 0, "partners": []}  # no index yet

    item = client.get("/map/about", params={"node_id": "b-config"}).json()
    assert item["kind"] == "item"
    assert (item["item"]["repo"], item["item"]["path"]) == ("app-b", "backend/config.py")
    assert [o["label"] for o in item["used_by"]] == ["routes", "README"]  # code before a document's mention
    assert item["place"]["top"] == top["app-b"]

    assert client.get("/map/about", params={"point": "nowhere"}).status_code == 404
    assert client.get("/map/about").status_code == 422


def test_agents_get_the_same_about_answer_by_name(monkeypatch, tmp_path: Path) -> None:
    from backend.lookup import about_text

    _client(monkeypatch, tmp_path)
    monkeypatch.setattr(main, "_evidence_cache", None)
    monkeypatch.setattr(main, "LOOKUP_INDEX_FILE", tmp_path / "missing-index.sqlite3")

    text = about_text(main.map_about_named(link=("app-a", "app-b")))
    assert text.splitlines()[0] == "app-a <-> app-b: 2 links"
    assert "routes imports config  app-a: src/routes.py" in text

    assert about_text(main.map_about_named("config")).startswith("config (code)  app-b: backend/config.py")


def test_a_file_is_placed_on_the_chosen_folder_or_the_part_that_holds_it(tmp_path: Path) -> None:
    site, tools = tmp_path / "Websites", tmp_path / "Tools"
    place = point_holding([str(site), str(tools)], None)
    assert place(site / "labs" / "index.html") == str(site)
    assert place(tools / "x.py") == str(tools)
    assert place(tmp_path / "Websites2" / "x.py") is None  # a name prefix is not a folder
    assert place(tmp_path / "elsewhere" / "x.py") is None

    parts = [f"{site}::labs", f"{site}::(root)"]
    inner = point_holding(parts, str(site))
    assert inner(site / "labs" / "src" / "a.ts") == f"{site}::labs"
    assert inner(site / "README.md") == f"{site}::(root)"
    assert inner(site / "archive" / "a.ts") is None  # no point for that part at this level
    assert inner(tools / "x.py") is None


def test_map_overlaps_keeps_lines_on_the_map_and_counts_the_rest_per_point() -> None:
    layer = {
        "status": "ok", "reason": None,
        "lines": [
            {"source": "a", "target": "b", "count": 5, "weight": 4.0, "methods": {"exact_file": 5}, "fingerprints": ["f"]},
            {"source": "a", "target": "outside:far", "count": 3, "weight": 3.0, "methods": {"semantic": 3}, "fingerprints": []},
        ],
        "inside": {"b": {"count": 2, "weight": 2.0, "methods": {"exact_file": 2}, "fingerprints": []},
                   "gone": {"count": 1, "weight": 1.0, "methods": {}, "fingerprints": []}},
        "ghosts": [{"id": "outside:far", "label": "far"}],
    }

    result = map_overlaps(layer, ["a", "b"])

    assert result["lines"] == [{"source": "a", "target": "b", "count": 5, "weight": 4.0, "methods": {"exact_file": 5}}]
    assert result["beyond"] == {"a": {"count": 3, "projects": [{"project": "far", "count": 3}]}}
    assert result["inside"] == {"b": {"count": 2, "methods": {"exact_file": 2}}}


def test_map_overlaps_endpoint_places_a_project_inside_a_chosen_folder_by_its_path(monkeypatch, tmp_path: Path) -> None:
    client = _client(monkeypatch, tmp_path)
    monkeypatch.setattr(main, "OVERLAP_STATUS_FILE", tmp_path / "missing-reviews.json")
    top = {p["label"]: p["id"] for p in client.get("/map/space").json()["points"]}
    site = Path(top["app-a"]) / "site"  # an indexed project inside app-a, which the graph does not name

    def finding(fingerprint: str, *locations: tuple[str, str]) -> dict:
        return {"fingerprint": fingerprint, "method": "exact_file", "score": 1.0, "known": False,
                "locations": [{"repo": repo, "path": path} for repo, path in locations]}

    report = {"status": "ok", "overlaps": [
        finding("f1", ("site", "index.html"), ("app-b", "backend/config.py")),
        finding("f2", ("site", "about.html"), ("far", "about.html")),
    ]}

    class Closed:
        def close(self) -> None:
            pass

    monkeypatch.setattr(main._lookup_query, "open_index", lambda path: Closed())
    monkeypatch.setattr(main._lookup_query, "findings_report", lambda conn, baseline=None: report)
    monkeypatch.setattr(main._project_pairs, "repo_roots", lambda conn: {"site": site, "far": tmp_path / "far"})

    answer = client.get("/map/overlaps").json()

    assert [(l["source"], l["target"], l["count"]) for l in answer["lines"]] == [
        tuple(sorted([top["app-a"], top["app-b"]])) + (1,)]
    assert answer["beyond"][top["app-a"]] == {"count": 1, "projects": [{"project": "far", "count": 1}]}


def test_map_families_groups_shared_files_by_project_and_a_family_can_be_marked_intended(monkeypatch, tmp_path: Path) -> None:
    client = _client(monkeypatch, tmp_path)
    monkeypatch.setattr(main, "OVERLAP_STATUS_FILE", tmp_path / "overlap-status.json")
    top = {p["label"]: p["id"] for p in client.get("/map/space").json()["points"]}

    def finding(fingerprint: str, *repos: str, method: str = "exact_file") -> dict:
        return {"fingerprint": fingerprint, "method": method, "score": 1.0, "known": False,
                "locations": [{"repo": repo, "path": f"tools/{fingerprint}.py"} for repo in repos]}

    report = {"status": "ok", "overlaps": [
        finding("t1", "one", "two", "three"),
        finding("t2", "one", "two", "three"),
        finding("pair", "one", "far"),
        finding("whole", "one", "two", method=main._findings_store.FOLDER_COPY),
    ]}

    class Closed:
        def close(self) -> None:
            pass

    roots = {"one": Path(top["app-a"]) / "one", "two": Path(top["app-a"]) / "two",
             "three": Path(top["app-b"]) / "three", "far": tmp_path / "far"}
    monkeypatch.setattr(main._lookup_query, "open_index", lambda path: Closed())
    monkeypatch.setattr(main._lookup_query, "findings_report", lambda conn, baseline=None: report)
    monkeypatch.setattr(main._project_pairs, "repo_roots", lambda conn: roots)

    answer = client.get("/map/families").json()

    assert [(f["projects"], f["files"], f["extra_copies"]) for f in answer["families"]] == [
        (["one", "three", "two"], 2, 4), (["far", "one"], 1, 1)]
    assert all(f["position"] for f in answer["families"])
    projects = {p["name"]: p for p in answer["projects"]}
    assert projects["three"]["folder_label"] == "app-b" and projects["three"]["position"]
    assert projects["far"]["folder"] is None

    client.patch("/overlap/status/t1", json={"status": "triaged"})
    before = client.get("/overlap/status").json()["pairs"]
    marked = client.post("/overlap/status/bulk", json={
        "keys": answer["families"][0]["fingerprints"], "status": "dismissed", "note": "intended"}).json()
    assert (marked["updated"], marked["status"]) == (2, "dismissed")
    assert marked["previous"] == {"t1": before["t1"], "t2": None}
    assert [f["projects"] for f in client.get("/map/families").json()["families"]] == [["far", "one"]]

    client.post("/overlap/status/restore", json={"previous": marked["previous"]})
    assert client.get("/overlap/status").json()["pairs"] == before
    assert len(client.get("/map/families").json()["families"]) == 2


def test_families_layout_keeps_projects_on_the_shell_and_puts_each_hub_between_its_projects() -> None:
    from backend.services.map_space import FAMILY_SHELL_RADIUS, families_layout

    projects = [f"project:p{n}" for n in range(8)]
    hubs = {"family:pair": projects[:2], "family:all": projects}

    positions = families_layout(projects, hubs)

    for project in projects:
        assert math.isclose(math.dist(positions[project], (0, 0, 0)), FAMILY_SHELL_RADIUS, abs_tol=1e-3)
    assert math.dist(positions["family:all"], (0, 0, 0)) < math.dist(positions["family:pair"], (0, 0, 0)) < FAMILY_SHELL_RADIUS
    assert families_layout(projects, hubs) == positions
