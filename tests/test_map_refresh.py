"""One refresh for the map's points and lines, and the coverage it reports (map plan, slice R1)."""

from __future__ import annotations

import json
import subprocess
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import lookup, main
from backend.services import findings as fs
from backend.services import graphify_service as service
from backend.services import lookup_index as index
from backend.services import map_refresh as mr

SHARED = "\n".join(f"Step {n}: check valve {n * 7} against the drawing and record the pressure in the log." for n in range(12))
OTHER = "\n".join(f"Invoice {n}: post line {n * 13} to the ledger before the month is closed." for n in range(12))


@pytest.fixture
def workspace(monkeypatch, tmp_path: Path):
    """Chosen folders on disk, a fake Graphify that maps their Markdown files, and every state file in tmp."""
    code, state = tmp_path / "code", tmp_path / "state"
    code.mkdir()
    state.mkdir()
    (tmp_path / "repo").mkdir()
    for name, value in {
        "_REPO_ROOT": tmp_path / "repo", "WORKSPACE_SCOPE_FILE": state / "workspace-scope.json",
        "SCAN_DIRS_FILE": state / "scan-dirs.json", "SETTINGS_FILE": state / "settings.json",
        "GRAPH_BUILDS_DIR": state / "graph-builds", "LOOKUP_INDEX_FILE": state / "lookup-index.sqlite3",
        "MAP_LAYOUT_FILE": state / "map-layout.json", "OVERLAP_STATUS_FILE": state / "overlap-status.json",
        "CLUSTER_SELECTION_FILE": state / "no-selection.json", "DEFAULT_GRAPH": str(state / "none.json"),
        "_graph_cache": None, "_summary_cache": {}, "_evidence_cache": None, "API_KEY": "",
        "_REBUILD_STATUS": {"status": "idle", "last_run": None},
    }.items():
        monkeypatch.setattr(main, name, value)

    class Workspace:
        root = code
        index = state / "lookup-index.sqlite3"
        slow: set[str] = set()  # folders Graphify does not finish in time
        timeouts: list[int] = []
        seen: list[dict] = []  # the progress shown while each folder is read
        client = TestClient(main.app)

        def write(self, path: str, text: str) -> Path:
            file = code / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(text, encoding="utf-8")
            return file

        def choose(self, *names: str, excluded: tuple[str, ...] = ()) -> None:
            main.WORKSPACE_SCOPE_FILE.write_text(json.dumps({
                "root": str(code), "profile_name": "Test", "included_paths": [str(code / n) for n in names],
                "excluded_paths": [str(code / n) for n in excluded]}), encoding="utf-8")

        def rebuild(self) -> dict:
            main._run_rebuild()
            return main.rebuild_status()

        def coverage(self) -> dict:
            return self.client.get("/map/space").json()["coverage"]

        def folders(self) -> dict[str, dict]:
            return {f["name"]: f for f in self.coverage()["folders"]}

        def lines(self) -> list[tuple[str, str, int]]:
            answer = self.client.get("/map/overlaps").json()
            return [(Path(l["source"]).name, Path(l["target"]).name, l["count"]) for l in answer["lines"]]

        def indexed(self) -> dict[str, Path]:
            return mr.read_index_state(self.index).roots

    space = Workspace()
    space.slow, space.timeouts, space.seen = set(), [], []

    def fake_update(target, *, cwd=None, timeout=300, out_dir=None):
        folder = Path(target)
        space.timeouts.append(timeout)
        space.seen.append(main.rebuild_status()["progress"])
        if folder.name in space.slow:
            raise service.GraphifyServiceError(service.GRAPHIFY_TIMEOUT, "timed out", status_code=504)
        files = sorted(folder.rglob("*.md"))
        if not files:
            raise service.GraphifyServiceError(service.GRAPHIFY_COMMAND_FAILED, "non-zero exit", status_code=503,
                                               stdout="[graphify watch] No code files found - nothing to rebuild.")
        nodes = [{"id": f.relative_to(folder).as_posix(), "label": f.stem, "file_type": "document",
                  "source_file": f.relative_to(folder).as_posix()} for f in files]
        if folder.name not in ("generated", "drafts"):  # one item important enough to show, so the folder has a point
            nodes.append({"id": "main", "label": "main()", "file_type": "code", "source_file": "src/main.py"})
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / "graph.json").write_text(json.dumps({"nodes": nodes, "links": []}), encoding="utf-8")
        return service.GraphifyCommandResult(["graphify"], 0, "", "")

    monkeypatch.setattr(main, "run_graphify_update", fake_update)
    return space


def test_one_rebuild_brings_the_points_the_index_and_the_lines_together(workspace) -> None:
    workspace.write("site/guide.md", SHARED)
    workspace.write("tools/manual.md", SHARED)
    workspace.choose("site", "tools")

    status = workspace.rebuild()

    assert (status["status"], status["skipped"], status["lookup_problems"], status["progress"]) == ("complete", [], [], None)
    assert workspace.lines() == [("site", "tools", 1)]
    coverage = workspace.coverage()
    assert (coverage["mapped"], coverage["checked"], coverage["recorded"]) == (2, 2, True)
    assert coverage["checked_at"] and coverage["note"] is None
    assert workspace.folders()["site"] == {
        "path": str(workspace.root / "site"), "name": "site", "mapped": True, "reason": None,
        "copies": "checked", "copies_reason": None, "files_compared": 1}
    assert workspace.client.get("/map/overlaps").json()["coverage"] == coverage
    # A second refresh does not add a second entry, and picks up a change on disk.
    workspace.write("tools/manual.md", OTHER)
    workspace.rebuild()
    assert workspace.indexed() == {"site": workspace.root / "site", "tools": workspace.root / "tools"}
    assert workspace.lines() == []


def test_progress_names_the_folder_its_number_and_the_phase(workspace, monkeypatch) -> None:
    workspace.write("site/guide.md", SHARED)
    workspace.write("tools/manual.md", SHARED)
    workspace.choose("site", "tools")
    reported: list[tuple] = []
    report = main._report_rebuild
    monkeypatch.setattr(main, "_report_rebuild", lambda *step: (reported.append(step), report(*step)))

    workspace.rebuild()

    assert workspace.seen[1] == {"phase": "map", "folder": "tools", "number": 2, "total": 2}
    assert reported == [("map", "site", 1, 2), ("map", "tools", 2, 2),
                        ("index", "site", 1, 2), ("index", "tools", 2, 2), ("copies", None, None, None)]
    assert workspace.timeouts == [main.GRAPH_REBUILD_TIMEOUT] * 2 == [1200] * 2


def test_every_chosen_folder_is_mapped_or_listed_with_the_reason(workspace) -> None:
    workspace.write("site/guide.md", SHARED)
    workspace.write("huge/guide.md", SHARED)
    workspace.write("old/guide.md", SHARED)
    (workspace.root / "empty").mkdir()
    workspace.write("generated/graphify-out/report.md", SHARED)  # Graphify reads it, the scope filter drops it
    workspace.choose("site", "huge", "empty", "generated", "old", excluded=("old",))
    workspace.slow = {"huge"}

    status = workspace.rebuild()

    assert len(status["skipped"]) == 3 and status["status"] == "complete"
    folders = workspace.folders()
    assert {name for name, f in folders.items() if f["mapped"]} == {"site"}
    assert "longer than the limit of 20 minutes" in folders["huge"]["reason"]
    assert folders["empty"]["reason"] == folders["generated"]["reason"] == mr.NOTHING_TO_MAP
    assert folders["old"]["reason"] == "excluded on Scope"
    # Not compared is said for each, with the same reason, and is not the same as "no overlap".
    assert {name: f["copies"] for name, f in folders.items()} == {
        "site": "checked", "huge": "not_checked", "empty": "not_checked", "generated": "not_checked", "old": "not_checked"}
    assert folders["huge"]["copies_reason"] == folders["huge"]["reason"]


def test_a_mapped_folder_without_a_point_says_why(workspace) -> None:
    workspace.write("site/guide.md", SHARED)
    workspace.write("drafts/idea.md", OTHER)
    workspace.choose("site", "drafts")
    workspace.rebuild()
    drafts = workspace.folders()["drafts"]
    assert (drafts["mapped"], drafts["reason"], drafts["copies"]) == (True, mr.HIDDEN_ONLY, "checked")
    everything = workspace.client.get("/map/space", params={"include_hidden": True}).json()["coverage"]
    assert all(f["reason"] is None for f in everything["folders"])
    site = str(workspace.root / "site")
    inside = workspace.client.get("/map/space", params={"folder": site}).json()["coverage"]
    assert all(f["reason"] is None for f in inside["folders"])


def test_a_hidden_only_folder_is_not_given_that_as_the_reason_it_was_not_compared() -> None:
    scope = {"included_paths": ["/w/drafts"], "coverage": {"mapped": ["/w/drafts"], "skipped": [], "lookup_problems": {}}}
    (folder,) = mr.coverage(scope, mr.IndexState(), lambda _path: None)["folders"]
    assert (folder["reason"], folder["copies_reason"]) == (mr.HIDDEN_ONLY, mr.NOT_COMPARED)


def test_nothing_to_map_anywhere_is_an_error_and_keeps_the_earlier_map(workspace) -> None:
    workspace.write("site/guide.md", SHARED)
    workspace.choose("site")
    workspace.rebuild()
    before = main.SETTINGS_FILE.read_text(encoding="utf-8")
    (workspace.root / "empty").mkdir()
    workspace.choose("empty")

    status = workspace.rebuild()

    assert (status["status"], status["error"]) == ("error", f"empty: {mr.NOTHING_TO_MAP}")
    assert main.SETTINGS_FILE.read_text(encoding="utf-8") == before


def test_an_indexed_project_inside_a_chosen_folder_is_not_a_copy_of_itself(workspace) -> None:
    workspace.write("sites/shop/guide.md", SHARED)
    workspace.write("sites/notes.md", OTHER)
    workspace.write("far/guide.md", OTHER)
    with closing(index.connect(workspace.index)) as conn:
        for name, root in {"shop": "sites/shop", "far": "far"}.items():
            graph = workspace.write(f"{root}/graphify-out/graph.json", json.dumps({"nodes": [
                {"id": "g", "label": "guide", "source_file": "guide.md", "file_type": "document"}], "links": []}))
            index.build_repo(conn, name, workspace.root / root, graph)
    workspace.choose("sites")

    workspace.rebuild()

    # The project outside the chosen folder stays indexed; the chosen folder is added beside the one inside it.
    assert set(workspace.indexed()) == {"far", "shop", "sites"}
    with closing(index.connect(workspace.index)) as conn:
        found = conn.execute("SELECT l.repo, l.path FROM finding_locations l JOIN findings f USING (finding_id) "
                             "WHERE f.kind = 'overlap' ORDER BY 1").fetchall()
        assert found == [("far", "guide.md"), ("sites", "notes.md")]
        # A lookup lists the inner project's file once, and its own graph file is still the one it is built from.
        assert conn.execute("SELECT r.name FROM nodes n JOIN repos r USING (repo_id) WHERE n.label = 'guide' ORDER BY 1"
                            ).fetchall() == [("far",), ("shop",)]
        recorded = dict(conn.execute("SELECT name, graph_path FROM repos"))
    assert recorded["shop"] == str(workspace.root / "sites/shop/graphify-out/graph.json")
    assert workspace.folders()["sites"]["files_compared"] == 2


def test_a_folder_that_shares_its_name_with_another_project_gets_its_own_lines(workspace, tmp_path: Path) -> None:
    workspace.write("one/app/guide.md", SHARED)
    workspace.write("two/app/other.md", OTHER)
    far = tmp_path / "far" / "app"
    far.mkdir(parents=True)
    (far / "guide.md").write_text(OTHER, encoding="utf-8")
    graph = tmp_path / "far-graph.json"
    graph.write_text(json.dumps({"nodes": [{"id": "g", "label": "guide", "source_file": "guide.md"}], "links": []}))
    with closing(index.connect(workspace.index)) as conn:
        index.build_repo(conn, "app", far, graph)
    workspace.choose("one/app", "two/app")

    workspace.rebuild()

    assert set(workspace.indexed()) == {"app", "one-app", "two-app"}
    answer = workspace.client.get("/map/overlaps").json()
    # The copy is in the far project, which is not on the map, though it has the folders' name.
    assert answer["lines"] == [] and answer["inside"] == {}
    assert answer["beyond"] == {str(workspace.root / "two/app"): {"count": 1, "projects": [{"project": "app", "count": 1}]}}


def test_folders_excluded_on_scope_are_not_compared(workspace, capsys) -> None:
    workspace.write("site/guide.md", OTHER)
    workspace.write("site/private/notes.md", SHARED)
    workspace.write("tools/manual.md", SHARED)
    workspace.choose("site", "tools", excluded=("site/private",))

    workspace.rebuild()
    assert workspace.lines() == []
    assert workspace.folders()["site"]["files_compared"] == 1

    assert lookup.main(["--index", str(workspace.index), "index", "scan"]) == 0  # the command keeps to it too
    assert workspace.lines() == []
    assert workspace.folders()["site"]["files_compared"] == 1


def test_a_failed_copy_check_keeps_the_new_map_and_says_so(workspace, monkeypatch) -> None:
    workspace.write("site/guide.md", SHARED)
    workspace.write("tools/manual.md", SHARED)
    workspace.choose("site", "tools")

    def broken(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(fs, "scan", broken)
    status = workspace.rebuild()

    assert status["status"] == "complete"
    assert status["lookup_problems"] == ["the copy check did not finish: disk full"]
    coverage = workspace.coverage()
    assert (coverage["mapped"], coverage["checked"]) == (2, 0)
    assert coverage["note"] == "the copy check did not finish: disk full"
    assert workspace.folders()["site"]["copies_reason"] == mr.NOT_COMPARED


def test_a_check_that_compared_meaning_keeps_doing_so(workspace, monkeypatch) -> None:
    workspace.write("site/guide.md", SHARED)
    workspace.choose("site")
    asked: list[str] = []

    def tier(index_file, url, model):
        asked.append(model)
        return lambda files, earlier: main._semantic_findings.SemanticResult((), "not run: no Ollama")

    monkeypatch.setattr(main._semantic_findings, "make_tier", tier)
    workspace.rebuild()
    assert asked == []
    with closing(index.connect(workspace.index)) as conn:
        conn.execute("UPDATE findings_scan SET value = 'some-model:latest, threshold 0.8, 3 pairs' WHERE key = 'semantic'")
        conn.commit()
    workspace.rebuild()
    assert asked == ["some-model:latest"]
    assert workspace.coverage()["note"] == "the similar-meaning check was not run: no Ollama"
    workspace.rebuild()
    assert asked[1:] == [main.SEMANTIC_MODEL_DEFAULT]


def test_an_older_map_and_an_older_check_claim_only_what_they_know(tmp_path: Path) -> None:
    here, gone = tmp_path / "here", tmp_path / "gone"
    scope = {"included_paths": [str(here), str(gone)]}
    state = mr.IndexState(roots={"here": here, "inner": gone / "inner"}, compared={"here": None, "inner": 4}, checked_at="then")

    answer = mr.coverage(scope, state, lambda path: str(path) if path == here else None)

    assert answer["recorded"] is False and answer["mapped"] == 1
    folders = {f["name"]: f for f in answer["folders"]}
    assert (folders["here"]["copies"], folders["here"]["files_compared"]) == ("checked", None)
    assert folders["gone"]["reason"] == mr.NOT_RECORDED
    assert (folders["gone"]["copies"], folders["gone"]["copies_reason"]) == ("partly", "only the indexed projects inside it: inner")
    assert mr.coverage(None, state, None) is None
    assert mr.coverage({"profile_name": "Uploaded"}, state, None) is None


def test_a_folder_with_only_hidden_items_or_no_text_is_said_to_be_so(tmp_path: Path) -> None:
    folder = tmp_path / "folder"
    scope = {"included_paths": [str(folder)], "coverage": {"mapped": [str(folder)], "skipped": []}}
    answer = mr.coverage(scope, mr.IndexState(roots={"folder": folder}, compared={"folder": 0}), lambda path: None)
    assert [(f["mapped"], f["reason"], f["copies"], f["copies_reason"]) for f in answer["folders"]] == [
        (True, mr.HIDDEN_ONLY, "not_checked", mr.NO_TEXT_FILES)]
    # Inside one folder the points are parts, not folders: nothing is said about points.
    assert mr.coverage(scope, mr.IndexState(), None)["folders"][0]["reason"] is None


def test_a_walk_that_stopped_at_its_limit_is_only_partly_checked(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(fs, "MAX_FOLDER_FILES", 2)
    folder = tmp_path / "folder"
    folder.mkdir()
    for n in range(4):
        (folder / f"{n}.md").write_text(SHARED + str(n), encoding="utf-8")
    graph = tmp_path / "graph.json"
    graph.write_text(json.dumps({"nodes": [], "links": []}))
    db = tmp_path / "state" / "index.sqlite3"
    with closing(index.connect(db)) as conn:
        index.build_repo(conn, "folder", folder, graph)
        fs.scan(conn)
    answer = mr.coverage({"included_paths": [str(folder)]}, mr.read_index_state(db), None)
    assert answer["folders"][0]["copies"] == "partly"
    assert answer["folders"][0]["copies_reason"] == "only the first 2 files were compared"


def test_own_files_gives_a_file_to_the_deepest_project_that_could_be_listed(tmp_path: Path) -> None:
    outer = fs.RepoListing("outer", tmp_path / "a", ("b/x.md", "bc/y.md", "z.md"), git=False)
    inner = fs.RepoListing("inner", tmp_path / "a" / "b", ("x.md",))
    assert [r.paths for r in fs.own_files([outer, inner])] == [("bc/y.md", "z.md"), ("x.md",)]
    unlisted = fs.RepoListing("inner", tmp_path / "a" / "b", None)
    assert fs.own_files([outer, unlisted])[0].paths == outer.paths  # nothing else reads those files
    assert fs.own_files([outer, inner], [tmp_path / "a"])[1].paths == ("x.md",)  # excluding a parent drops nothing


def test_a_git_project_is_added_and_compared_by_its_tracked_files(workspace) -> None:
    workspace.write("app/guide.md", SHARED)
    workspace.write("app/untracked.md", OTHER)
    workspace.write("notes/copy.md", SHARED)
    for args in (["init", "-q"], ["add", "guide.md"]):
        subprocess.run(["git", "-C", str(workspace.root / "app"), *args], check=True, capture_output=True)
    workspace.choose("app", "notes")
    workspace.rebuild()
    assert workspace.lines() == [("app", "notes", 1)]
    assert workspace.folders()["app"]["files_compared"] == 1
