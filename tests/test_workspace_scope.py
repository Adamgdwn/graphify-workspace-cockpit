from __future__ import annotations

import os
from pathlib import Path

from fastapi.testclient import TestClient

from backend import main, workspace_scope
from backend.routes.workspace_scope import suggested_workspace_roots
from backend.workspace_scope import (
    apply_signal_tiers_to_graph,
    filter_workspace_scope_graph,
    inspect_workspace_scope,
    normalize_workspace_scope_profile,
    workspace_scope_scan_roots,
)


def _touch(path: Path, content: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)


def _flatten(node: dict) -> dict[str, dict]:
    items = {node["relative_path"]: node}
    for child in node.get("children", []):
        items.update(_flatten(child))
    return items


def test_inspect_workspace_scope_reports_default_exclusions_without_file_contents(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    (root / ".git").mkdir(parents=True)
    (root / "node_modules" / "pkg").mkdir(parents=True)
    (root / "graphify-out" / "cache").mkdir(parents=True)
    (root / "workspace" / "state").mkdir(parents=True)
    _touch(root / "package.json", "{}")
    _touch(root / "package-lock.json", "{}")
    _touch(root / "src" / "app.py", "print('hello')")
    _touch(root / ".env", "SUPER_SECRET_VALUE=do-not-return")
    _touch(root / "credentials" / "api-key.txt", "do-not-return-either")
    for index in range(20):
        _touch(root / "node_modules" / "pkg" / f"ignored-{index}.js", "ignored")

    summary = inspect_workspace_scope(root, max_depth=3)

    flat = _flatten(summary["tree"])
    assert summary["root"]["path"] == str(root.resolve())
    assert summary["tree"]["project_type"] == "git-repo"
    assert summary["tree"]["state"] == "partial"
    assert flat[".git"]["state"] == "excluded"
    assert flat["node_modules"]["state"] == "excluded"
    assert flat["graphify-out"]["state"] == "excluded"
    assert flat["workspace/state"]["state"] == "excluded"
    assert flat["package-lock.json"]["state"] == "excluded"
    assert flat[".env"]["state"] == "excluded"
    assert flat["credentials"]["state"] == "excluded"
    assert summary["root"]["estimated_file_count"] == 2
    assert flat["node_modules"]["estimated_file_count"] == 0
    assert flat["node_modules"]["estimated_excluded_count"] == 1
    assert "Secret-like path detected" in flat[".env"]["reasons"][0]
    assert "SUPER_SECRET_VALUE" not in str(summary)
    assert "do-not-return-either" not in str(summary)


def test_inspect_workspace_scope_stops_expansion_at_child_repo_boundary(tmp_path: Path) -> None:
    root = tmp_path / "code"
    app = root / "Applications" / "demo-app"
    (app / ".git").mkdir(parents=True)
    _touch(app / "package.json", "{}")
    _touch(app / "src" / "main.ts", "console.log('hidden from tree summary')")

    summary = inspect_workspace_scope(root, max_depth=5)
    flat = _flatten(summary["tree"])

    assert flat["Applications"]["state"] == "included"
    assert flat["Applications/demo-app"]["project_type"] == "git-repo"
    assert flat["Applications/demo-app"]["children"] == []
    assert flat["Applications/demo-app"]["estimated_file_count"] == 2


def test_inspect_workspace_scope_adds_up_counts_through_the_tree(tmp_path: Path) -> None:
    root = tmp_path / "code"
    _touch(root / "top.py")
    _touch(root / "a" / "one.py")
    _touch(root / "a" / "b" / "two.py")
    _touch(root / "a" / "b" / "c" / "d" / "deep.py")
    _touch(root / "a" / "b" / "logo.png")
    _touch(root / "a" / "node_modules" / "pkg" / "index.js")

    summary = inspect_workspace_scope(root, max_depth=2)
    flat = _flatten(summary["tree"])

    assert summary["root"]["estimated_file_count"] == 4
    assert summary["root"]["estimated_excluded_count"] == 2
    assert flat["a"]["estimated_file_count"] == 3
    assert flat["a/b"]["estimated_file_count"] == 2
    assert flat["a/b"]["children"] == []
    assert flat["a/node_modules"]["estimated_excluded_count"] == 1


def test_workspace_scope_inspect_endpoint_returns_safe_tree(monkeypatch, tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    _touch(root / ".env.local", "PRIVATE_TOKEN=do-not-leak")
    _touch(root / "project" / "pyproject.toml", "[project]\nname = 'demo'\n")
    monkeypatch.setattr(main, "API_KEY", "")
    client = TestClient(main.app)

    response = client.post(
        "/workspace-scope/inspect",
        json={"root": str(root), "max_depth": 3},
    )

    assert response.status_code == 200
    body = response.json()
    flat = _flatten(body["tree"])
    assert body["root"]["path"] == str(root.resolve())
    assert ".env.local" in flat
    assert flat[".env.local"]["state"] == "excluded"
    assert "PRIVATE_TOKEN" not in response.text


def test_workspace_scope_inspect_endpoint_rejects_missing_root() -> None:
    client = TestClient(main.app)

    response = client.post(
        "/workspace-scope/inspect",
        json={"root": "/definitely/not/a/workspace/root"},
    )

    assert response.status_code == 422
    assert "Root does not exist" in response.json()["detail"]


def test_suggested_workspace_roots_prefers_repo_parent(tmp_path: Path) -> None:
    repo = tmp_path / "projects" / "graphify-workspace-cockpit"
    state = repo / "workspace" / "state"
    graph = repo / "workspace" / "demo" / "graph.json"
    state.mkdir(parents=True)
    graph.parent.mkdir(parents=True)
    graph.write_text("{}")

    suggestions = suggested_workspace_roots(
        repo_root=repo,
        workspace_state=state,
        graph_path=graph,
        home=tmp_path,
    )

    assert suggestions["initial_root"] == str(repo.parent.resolve())
    assert str(repo.resolve()) in suggestions["roots"]
    assert suggestions["repo_root"] == str(repo.resolve())
    assert suggestions["state_dir"] == str(state.resolve())
    assert suggestions["graph_path"] == str(graph.resolve())


def test_suggested_workspace_roots_allows_no_active_graph(tmp_path: Path) -> None:
    repo = tmp_path / "projects" / "graphify-workspace-cockpit"
    state = repo / "workspace" / "state"
    state.mkdir(parents=True)

    suggestions = suggested_workspace_roots(
        repo_root=repo,
        workspace_state=state,
        graph_path=None,
        home=tmp_path,
    )

    assert suggestions["initial_root"] == str(repo.parent.resolve())
    assert suggestions["graph_path"] == ""


def test_suggested_workspace_roots_includes_all_home_onedrives(tmp_path: Path) -> None:
    repo = tmp_path / "projects" / "graphify-workspace-cockpit"
    state = repo / "workspace" / "state"
    personal = tmp_path / "OneDrive"
    operations = tmp_path / "OneDrive - A.G. Operations Ltd"
    client = tmp_path / "OneDrive - Prime Boiler Services Ltd"
    for path in (state, personal, operations, client):
        path.mkdir(parents=True)

    suggestions = suggested_workspace_roots(
        repo_root=repo,
        workspace_state=state,
        graph_path=None,
        home=tmp_path,
    )

    roots = set(suggestions["roots"])
    assert str(personal.resolve()) in roots
    assert str(operations.resolve()) in roots
    assert str(client.resolve()) in roots


def test_workspace_scope_profile_endpoint_persists_normalized_scope(monkeypatch, tmp_path: Path) -> None:
    state_file = tmp_path / "state" / "workspace-scope.json"
    root = tmp_path / "code"
    included = root / "agents"
    excluded = root / ".claude"
    included.mkdir(parents=True)
    excluded.mkdir(parents=True)
    monkeypatch.setattr(main, "WORKSPACE_SCOPE_FILE", state_file)
    monkeypatch.setattr(main, "API_KEY", "")
    client = TestClient(main.app)

    save_response = client.put(
        "/workspace-scope",
        json={
            "root": str(root),
            "profile_name": "All Code",
            "included_paths": [str(included)],
            "excluded_paths": [str(excluded)],
            "signal": {"hide_low_signal": True, "show_generated": False},
        },
    )

    assert save_response.status_code == 200
    saved = save_response.json()["profile"]
    assert saved["root"] == str(root.resolve())
    assert saved["profile_name"] == "All Code"
    assert saved["included_paths"] == [str(included.resolve())]
    assert saved["excluded_paths"] == [str(excluded.resolve())]
    assert saved["signal"]["min_visible_signal"] == "important"

    load_response = client.get("/workspace-scope")
    assert load_response.status_code == 200
    assert load_response.json()["profile"] == saved
    assert state_file.exists()


def test_workspace_scope_profile_rejects_paths_outside_root(monkeypatch, tmp_path: Path) -> None:
    state_file = tmp_path / "state" / "workspace-scope.json"
    root = tmp_path / "code"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    monkeypatch.setattr(main, "WORKSPACE_SCOPE_FILE", state_file)
    client = TestClient(main.app)

    response = client.put(
        "/workspace-scope",
        json={
            "root": str(root),
            "included_paths": [str(outside)],
        },
    )

    assert response.status_code == 422
    assert "must stay within root" in response.json()["detail"]
    assert not state_file.exists()


def test_workspace_scope_profile_rejects_empty_selection(monkeypatch, tmp_path: Path) -> None:
    state_file = tmp_path / "state" / "workspace-scope.json"
    root = tmp_path / "code"
    root.mkdir()
    monkeypatch.setattr(main, "WORKSPACE_SCOPE_FILE", state_file)
    client = TestClient(main.app)

    response = client.put(
        "/workspace-scope",
        json={
            "root": str(root),
            "profile_name": "Empty Scope",
            "included_paths": [],
        },
    )

    assert response.status_code == 422
    assert "Select at least one included folder" in response.json()["detail"]
    assert not state_file.exists()


def test_workspace_scope_profile_rejects_default_ignored_included_path(monkeypatch, tmp_path: Path) -> None:
    state_file = tmp_path / "state" / "workspace-scope.json"
    root = tmp_path / "code"
    ignored = root / "node_modules"
    ignored.mkdir(parents=True)
    monkeypatch.setattr(main, "WORKSPACE_SCOPE_FILE", state_file)
    client = TestClient(main.app)

    response = client.put(
        "/workspace-scope",
        json={
            "root": str(root),
            "profile_name": "Ignored Scope",
            "included_paths": [str(ignored)],
        },
    )

    assert response.status_code == 422
    assert "default-ignored paths" in response.json()["detail"]
    assert not state_file.exists()


def test_workspace_scope_profile_rejects_onedrive_account_root(monkeypatch, tmp_path: Path) -> None:
    one_drive = tmp_path / "OneDrive"
    one_drive.mkdir()
    monkeypatch.setenv("OneDrive", str(one_drive))

    response = TestClient(main.app).put(
        "/workspace-scope",
        json={
            "root": str(one_drive),
            "profile_name": "Unsafe OneDrive",
            "included_paths": [str(one_drive)],
        },
    )

    assert response.status_code == 422
    assert "OneDrive account roots" in response.json()["detail"]


def test_inspect_workspace_scope_marks_onedrive_root_excluded(monkeypatch, tmp_path: Path) -> None:
    one_drive = tmp_path / "OneDrive - Example"
    one_drive.mkdir()
    monkeypatch.setenv("OneDriveCommercial", str(one_drive))

    summary = inspect_workspace_scope(one_drive)

    assert summary["tree"]["state"] == "excluded"
    assert "OneDrive account roots are excluded" in summary["tree"]["reasons"][0]
    assert summary["tree"]["estimated_file_count"] == 0
    assert summary["tree"]["children"] == []
    assert "OneDrive account root was not expanded." in summary["tree"]["warnings"]


def test_workspace_scope_scan_roots_skips_stale_onedrive_account_root(monkeypatch, tmp_path: Path) -> None:
    one_drive = tmp_path / "OneDrive"
    one_drive.mkdir()
    monkeypatch.setenv("OneDrive", str(one_drive))
    profile = {
        "root": str(one_drive),
        "profile_name": "Stale OneDrive",
        "included_paths": [str(one_drive)],
        "excluded_paths": [],
    }

    assert workspace_scope_scan_roots(profile) == []


def test_workspace_scope_allows_narrow_folder_inside_onedrive(monkeypatch, tmp_path: Path) -> None:
    one_drive = tmp_path / "OneDrive"
    project = one_drive / "Local Project"
    project.mkdir(parents=True)
    monkeypatch.setenv("OneDrive", str(one_drive))

    profile = normalize_workspace_scope_profile({
        "root": str(one_drive),
        "profile_name": "Narrow OneDrive Folder",
        "included_paths": [str(project)],
    })

    assert profile["included_paths"] == [str(project.resolve())]
    assert workspace_scope_scan_roots(profile) == [project.resolve()]


def test_workspace_scope_scan_roots_uses_only_selected_includes(tmp_path: Path) -> None:
    root = tmp_path / "code"
    agents = root / "agents"
    app = root / "Applications" / "demo"
    nested = agents / "child"
    ignored = root / "node_modules"
    for path in (agents, app, nested, ignored):
        path.mkdir(parents=True)

    roots = workspace_scope_scan_roots({
        "root": str(root),
        "included_paths": [str(nested), str(agents), str(app), str(ignored)],
        "excluded_paths": [],
    })

    assert roots == [agents.resolve(), app.resolve()]


def test_workspace_scope_scan_roots_keeps_explicit_includes_under_excluded_parent(tmp_path: Path) -> None:
    root = tmp_path / "code"
    agents = root / "agents"
    app = agents / "demo-app"
    app.mkdir(parents=True)

    roots = workspace_scope_scan_roots({
        "root": str(root),
        "included_paths": [str(app)],
        "excluded_paths": [str(root), str(agents)],
    })

    assert roots == [app.resolve()]


def test_signal_tiering_demotes_low_signal_and_keeps_source_of_truth(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "README.md").write_text("# Demo")
    (repo / "src").mkdir()
    (repo / "src" / "worker.py").write_text("print('ok')")
    (repo / "src" / "contracts").mkdir()
    (repo / "src" / "contracts" / "public-api.d.ts").write_text("export interface PublicApi {}")
    (repo / "node_modules" / "@types" / "react").mkdir(parents=True)
    (repo / "node_modules" / "@types" / "react" / "index.d.ts").write_text("declare namespace React {}")
    (repo / "src" / "global.d.ts").write_text("declare global {}")
    (repo / "next-env.d.ts").write_text("/// generated")
    (repo / "package-lock.json").write_text("{}")
    graph = {
        "nodes": [
            {"id": "readme", "label": "README", "source_file": "README.md", "file_type": "document"},
            {"id": "worker", "label": "worker", "source_file": "src/worker.py"},
            {"id": "contract", "label": "PublicApi", "source_file": "src/contracts/public-api.d.ts"},
            {"id": "react-types", "label": "React types", "source_file": "node_modules/@types/react/index.d.ts"},
            {"id": "ambient", "label": "global", "source_file": "src/global.d.ts"},
            {"id": "next", "label": "next-env", "source_file": "next-env.d.ts"},
            {"id": "lock", "label": "lock", "source_file": "package-lock.json"},
        ],
        "links": [
            {"source": "readme", "target": "worker", "relation": "mentions"},
            {"source": "worker", "target": "next", "relation": "related"},
        ],
    }

    tiered = apply_signal_tiers_to_graph(graph, scan_root=repo)
    tiers = {node["id"]: node["signal_tier"] for node in tiered["nodes"]}
    importance = {node["id"]: node["importance_tier"] for node in tiered["nodes"]}
    reasons = {node["id"]: node["importance_reason"] for node in tiered["nodes"]}

    assert tiers["readme"] == "important"
    assert tiers["worker"] == "evidence"
    assert tiers["contract"] == "important"
    assert tiers["react-types"] == "hidden"
    assert tiers["ambient"] == "hidden"
    assert tiers["next"] == "hidden"
    assert tiers["lock"] == "hidden"
    assert importance["readme"] == "anchor"
    assert importance["contract"] == "interface"
    assert importance["react-types"] == "hidden"
    assert reasons["contract"] == "workspace-owned type contract"
    assert reasons["react-types"] == "dependency type declaration"
    assert reasons["ambient"] == "ambient type declaration"


def test_scope_filter_adds_signal_metadata_and_counts(tmp_path: Path) -> None:
    root = tmp_path / "code"
    app = root / "app"
    app.mkdir(parents=True)
    (app / "README.md").write_text("# App")
    (app / "next-env.d.ts").write_text("/// generated")
    graph = {
        "nodes": [
            {"id": "readme", "label": "README", "source_file": "README.md", "file_type": "document"},
            {"id": "generated", "label": "next-env", "source_file": "next-env.d.ts"},
        ],
        "links": [{"source": "readme", "target": "generated", "relation": "mentions"}],
    }
    profile = {
        "root": str(root),
        "profile_name": "Scoped",
        "included_paths": [str(app)],
        "excluded_paths": [str(root)],
    }

    filtered, stats = filter_workspace_scope_graph(graph, profile, app)

    assert [node["signal_tier"] for node in filtered["nodes"]] == ["important", "hidden"]
    assert filtered["nodes"][0]["signal_reason"] == "source-of-truth file"
    assert filtered["nodes"][0]["importance_tier"] == "anchor"
    assert stats["signal_counts"]["important"] == 1
    assert stats["signal_counts"]["hidden"] == 1
    assert stats["importance_counts"]["anchor"] == 1
    assert stats["importance_counts"]["hidden"] == 1


def test_scope_filter_lists_onedrive_folders_once_per_graph(monkeypatch, tmp_path: Path) -> None:
    root = tmp_path / "code"
    root.mkdir()
    calls = []

    def fake_candidates():
        calls.append(1)
        return []

    monkeypatch.setattr(workspace_scope, "_candidate_onedrive_account_roots", fake_candidates)
    graph = {
        "nodes": [{"id": f"n{index}", "source_file": f"file{index}.py"} for index in range(50)],
        "links": [],
    }

    filtered, _ = filter_workspace_scope_graph(graph, {"root": str(root)}, root)

    assert len(filtered["nodes"]) == 50
    assert len(calls) == 1


def test_path_is_within_matches_folders_not_name_prefixes(tmp_path: Path) -> None:
    parent = tmp_path / "app"

    assert workspace_scope._path_is_within(parent, parent)
    assert workspace_scope._path_is_within(parent / "src" / "main.py", parent)
    assert not workspace_scope._path_is_within(tmp_path / "app2" / "main.py", parent)
    assert not workspace_scope._path_is_within(tmp_path, parent)
    assert workspace_scope._path_is_within(parent, Path(parent.anchor))
    if os.name == "nt":
        assert workspace_scope._path_is_within(Path(str(parent / "x").upper()), parent)
