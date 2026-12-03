"""The Working copies view, the owner's review and recommendations (Chunk 11, slice 11d)."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import lookup, main
from backend.services import release_comparison as release
from backend.services import working_copies as wc
from backend.services import working_copy_report as report
from lookup_fixtures import build_index
from test_working_copies import planted  # noqa: F401  (the fixture)
from test_working_copies import FILES, _git, _repo, _write

ALPHA, CLONE = "profile:Code/alpha", "profile:Code/alpha-clone"
BACKUP, ORG = "profile:Old stuff/Ledger backup 2026", "org:Projects/Alpha (copy)"


@pytest.fixture
def client(monkeypatch, planted: dict, tmp_path: Path) -> TestClient:  # noqa: F811
    db_path = build_index(tmp_path / "index")
    wc.roots_path(db_path).write_text(json.dumps({"agent_logs": [], "roots": [
        {"label": root.label, "path": str(root.path), "mode": root.mode} for root in planted["roots"]]}))
    assert lookup.main(["--index", str(db_path), "copies", "scan"]) == 0
    monkeypatch.setattr(main, "LOOKUP_INDEX_FILE", db_path)
    monkeypatch.setattr(main, "OVERLAP_STATUS_FILE", tmp_path / "overlap-status.json")
    monkeypatch.setattr(main, "RECOMMENDATIONS_DIR", tmp_path / "recommendations")
    monkeypatch.setattr(main, "API_KEY", "")
    return TestClient(main.app)


def _group(client: TestClient) -> dict:
    body = client.get("/api/working-copies").json()
    assert body["status"] == "ok" and len(body["groups"]) == 1
    return body["groups"][0]


def _roles(group: dict) -> dict[str, str]:
    return {copy["handle"]: copy["role"] for copy in group["copies"]}


def test_a_diverged_group_suggests_a_copy_to_keep_and_what_to_do_with_the_rest(client) -> None:
    group = _group(client)
    assert group["status"] == "diverged" and group["computed_current"] is None and group["needs_attention"]
    assert group["keeper"] == ALPHA and group["owner_current"] is None  # a git copy, then the newest
    assert _roles(group) == {ALPHA: "suggested", CLONE: "in step", BACKUP: "holds work", ORG: "behind"}
    assert group["next_steps"][0] == f"Choose the copy to keep and mark it current. Suggested: {ALPHA}."
    assert set(group["next_steps"][1:]) == {  # in the group's order, newest change first
        f"Review {CLONE} against {ALPHA}. Their recorded Git comparison shows no work unique to {CLONE}.",
        f"Review the file differences between {BACKUP} and {ALPHA} before choosing which to keep.",
        f"Review the file differences between {ORG} and {ALPHA} before choosing which to keep.",
    }
    backup = next(copy for copy in group["copies"] if copy["handle"] == BACKUP)
    assert backup["who"] == "2 changed files (no record 2)" and backup["has"].startswith("1 file only here")
    assert "src/module_1.py" in backup["file_age"]["in_reference"]["files"]
    assert next(c for c in group["copies"] if c["handle"] == CLONE)["file_age"] is None


def test_the_owner_marks_a_copy_current_and_dismisses_one_kept_on_purpose(client) -> None:
    fingerprint = _group(client)["fingerprint"]
    url = f"/api/working-copies/{fingerprint}"
    assert client.patch(url, json={"current_copy": BACKUP}).json()["current_copy"] == BACKUP
    group = _group(client)
    assert group["keeper"] == BACKUP and group["owner_current"] == BACKUP and _roles(group)[BACKUP] == "current"
    steps = group["next_steps"]
    assert not any(step.startswith("Choose") for step in steps)
    assert any(f"file differences between {ALPHA} and {BACKUP}" in step for step in steps)

    client.patch(url, json={"dismissed_copies": [ORG]})
    group = _group(client)
    assert _roles(group)[ORG] == "dismissed" and not any(ORG in step for step in group["next_steps"])
    assert group["owner_current"] == BACKUP  # an earlier choice is kept

    assert client.patch(url, json={"current_copy": None}).json()["current_copy"] is None
    assert _group(client)["keeper"] == ALPHA
    assert client.patch(url, json={"current_copy": "profile:elsewhere"}).status_code == 422
    assert client.patch("/api/working-copies/folder_copy:nope", json={"status": "dismissed"}).status_code == 404

    client.patch(url, json={"status": "dismissed"})
    group = _group(client)
    assert group["review_status"] == "dismissed" and group["next_steps"] == [] and not group["needs_attention"]


def test_create_task_words_the_next_steps_and_keeps_the_fingerprint(client) -> None:
    fingerprint = _group(client)["fingerprint"]
    client.patch(f"/api/working-copies/{fingerprint}", json={"current_copy": BACKUP})
    response = client.post("/recommendations/from-working-copy", json={"fingerprint": fingerprint})
    assert response.status_code == 201
    rec = response.json()
    assert rec["title"] == "Review overlapping copies of Ledger backup 2026" and rec["risk"] == "medium"
    assert rec["working_copy"] == {"fingerprint": fingerprint, "status": "diverged", "keeper": BACKUP}
    assert rec["action_plan"]["canonical_target"] == f"Compare with {BACKUP}"
    assert rec["action_plan"]["merge_sources"] == []
    assert report.HANDS_OFF in rec["summary"] and rec["evidence"][0] in {ALPHA, CLONE, BACKUP, ORG}

    record = client.patch(f"/api/working-copies/{fingerprint}",
                          json={"status": "task-created", "recommendation_id": rec["id"]}).json()
    assert record["recommendation_id"] == rec["id"] and not _group(client)["needs_attention"]
    assert client.post("/recommendations/from-working-copy", json={"fingerprint": "x"}).status_code == 404


def test_before_the_first_copy_scan_the_view_says_how_to_run_it(tmp_path: Path) -> None:
    body = report.copy_report(tmp_path / "lookup-index.sqlite3", {})
    assert body["status"] == "not_scanned" and "copies scan" in body["reason"] and body["groups"] == []
    assert not wc.inventory_path(tmp_path / "lookup-index.sqlite3").exists()  # reading created nothing


@pytest.mark.parametrize("ahead, rebuilds", [(True, 1), (False, 2)])
def test_retained_release_comparisons_explain_git_source_and_package_files(tmp_path, monkeypatch, ahead, rebuilds):
    root = tmp_path / "projects"
    base = FILES | {"pyproject.toml": "[project]\n", "README.md": "original\n"}
    source = _repo(root / "source", base | {"tools/check.py": "pass\n"}, "https://example.org/sample")
    for n in range(rebuilds):
        package = _write(root / f"build-{n}" / "sample-1.2b1",
                         base | {"PKG-INFO": "Version: 1.2b1\n", "setup.cfg": "[egg_info]\n"})
        for changed in ("README.md", *(f"src/module_{i}.py" for i in range(4))):
            os.utime(package / changed, (1_600_000_000, 1_600_000_000))
    _write(source, {"README.md": "revised documentation\n"})
    if ahead:
        _git("-C", str(source), "update-ref", "refs/remotes/origin/main", "HEAD")
        _git("-C", str(source), "branch", "--set-upstream-to=origin/main")
        _write(source, {f"src/module_{i}.py": f"def revised_{i}(): pass\n" for i in range(4)})
    _git("-C", str(source), "add", ".")
    _git("-C", str(source), "commit", "-qm", "revise source")
    db = tmp_path / "lookup-index.sqlite3"
    wc.roots_path(db).write_text(json.dumps({"roots": [{"label": "sample", "path": str(root), "mode": "full"}],
                                            "agent_logs": []}))
    assert lookup.main(["--index", str(db), "copies", "scan"]) == 0
    monkeypatch.setattr(main, "LOOKUP_INDEX_FILE", db)
    monkeypatch.setattr(main, "OVERLAP_STATUS_FILE", tmp_path / "reviews.json")
    monkeypatch.setattr(main, "API_KEY", "")
    api = TestClient(main.app)
    group = _group(api)
    assert group["release_comparison"] and group["status"] == "diverged"
    assert group["keeper"] == "sample:source" and group["needs_attention"]
    packages = [c for c in group["copies"] if c["release_package"]]
    assert len(packages) == rebuilds and all(c["role"] == "release package" for c in packages)
    for c in packages:
        assert "README.md" in c["file_age"]["here"]["files"]
        assert not c["file_age"]["here"]["folders"]
        assert "tools/check.py" not in c["file_age"]["here"]["files"]
        assert c["has"] == "likely release packaging (PKG-INFO, setup.cfg)"
        assert "README.md" in c["lacks"] and "absent from the distribution (tools/check.py)" in c["lacks"]
        if ahead:
            assert c["source_paths"]["newer_in_keeper"] == ["README.md", *(f"src/module_{i}.py" for i in range(4))]
    steps = "\n".join(group["next_steps"])
    assert "README.md" in steps and ("src/module_1.py" in steps) == ahead
    assert ("1 commit ahead of its recorded upstream" in steps) == ahead
    assert "Fold" not in steps and "Archive" not in steps
    task = report.copy_task(group)
    assert task["action_plan"]["merge_sources"] == [] and task["action_plan"]["concrete_steps"] == group["next_steps"]
    # An owner-selected distribution reverses the direction of the same evidence.
    reversed_group = report.copy_report(db, {group["fingerprint"]: {"current_copy": packages[0]["handle"]}})["groups"][0]
    src = next(c for c in reversed_group["copies"] if c["handle"] == "sample:source")
    assert "PKG-INFO" in src["lacks"] and "README.md" in src["has"]
    assert ("1 commit ahead" in "\n".join(reversed_group["next_steps"])) == ahead
    assert any("tools/check.py" in step for step in reversed_group["next_steps"])


def test_stale_subfolders_use_only_directional_evidence_from_the_retained_pair():
    common = dict(mode="full", kind="project", worktree=False, in_verdict=True, newest_change_ns=0,
                  branch=None, unpushed=None, uncommitted=[])
    reference, old = "code:current", "code:backup"
    different = ["src/a", "src/b", "mix/c", "mix/d", "equal", "docs/a", "docs/b"]
    left = dict(commits=0, uncommitted=0, only=[], newer=different)
    right = dict(commits=0, uncommitted=0, only=["docs/unique"], newer=["equal", "mix/other"])
    pair = dict(a=reference, b=old, a_has=left, b_has=right, unconfirmed=0, basis="files")
    candidate = dict(common, handle=old)
    detail = dict(copies=[dict(common, handle=reference), candidate], pairs=[pair],
                  status="diverged", current=reference)

    def row(keeper=reference):
        view = report.group_view("case", "Diverged", detail, {}, {"current_copy": keeper}, set())
        return next(c for c in view["copies"] if c["handle"] != keeper)

    age = row()["file_age"]
    assert age["here"]["folders"] == [{"path": "src", "older_files": 2}]
    assert age["here"]["files"] == sorted(set(different) - {"equal"})
    assert age["same_time"] == ["equal"] and age["in_reference"]["files"] == ["mix/other"]
    assert row(old)["file_age"]["in_reference"] == age["here"]
    assert "equal" not in row()["source_paths"].get("newer_in_keeper", [])
    right.update(only=[], newer=[])
    assert row()["file_age"]["here"]["folders"][0] == {"path": ".", "older_files": len(different)}
    pair["unconfirmed"] = 1
    assert row()["file_age"]["here"]["folders"] == []
    pair["unconfirmed"] = 0
    for overrides in [dict(mode="metadata"), dict(uncommitted=["local.py"]),
                      dict(kind="git", unpushed=1), dict(kind="git", unpushed=None)]:
        candidate.update(common)
        candidate.update(overrides)
        assert row()["file_age"]["here"]["folders"] == []
        assert row()["file_age"]["here"]["files"]


def test_release_classification_keeps_authored_config_nested_files_and_new_source_visible():
    side = {"newer": ["setup.cfg"], "only": ["PKG-INFO", "src/PKG-INFO", "src/fix.py"], "uncommitted": 0, "commits": 0}
    evidence = release.explain_side(side, distribution=True, peer_distribution=False)
    assert evidence.packaging == "likely release packaging (PKG-INFO)"
    assert "setup.cfg" in evidence.work and "src/fix.py" in evidence.work and "src/PKG-INFO" in evidence.work
    ordinary = release.explain_side(side, distribution=False, peer_distribution=False)
    assert ordinary.packaging == "" and "PKG-INFO" in ordinary.work


def test_release_metadata_alone_needs_no_merge_but_unconfirmed_files_still_need_review():
    source, package = "code:source", "code:sample-1.2"
    common = dict(mode="full", worktree=False, in_verdict=True, newest_change_ns=0,
                  branch=None, unpushed=None, uncommitted=[])
    empty = dict(commits=0, uncommitted=0, only=[], newer=[])
    pair = dict(a=source, b=package, basis="files", a_has=empty,
                b_has={**empty, "only": ["PKG-INFO", "setup.cfg"]}, unconfirmed=0)
    detail = dict(status="diverged", current=None, pairs=[pair],
                  copies=[dict(common, handle=source, kind="git"), dict(common, handle=package, kind="project")])
    view = report.group_view("test", "Diverged", detail, {}, {}, {package})
    assert not view["needs_attention"] and not view["next_steps"]
    pair["unconfirmed"] = 2
    detail["copies"][0]["uncommitted"] = ["src/local.py"]
    view = report.group_view("test", "Diverged", detail, {}, {}, {package})
    assert view["needs_attention"]
    assert any("2 unconfirmed" in step for step in view["next_steps"])
    assert any("src/local.py" in step for step in view["next_steps"])
    dismissed = report.group_view("test", "Diverged", detail, {}, {"status": "dismissed"}, {package})
    assert not dismissed["needs_attention"] and not dismissed["next_steps"]


def test_distribution_detection_requires_a_plain_versioned_folder_and_root_metadata(tmp_path):
    inventory = wc.connect_inventory(tmp_path / "inventory.sqlite3")
    try:
        for number, (folder, kind, path) in enumerate([
                ("library-2.0", "project", "PKG-INFO"), ("checkout-2.0", "git", "PKG-INFO"),
                ("build", "project", "PKG-INFO"), ("app-3.0", "project", "setup.cfg"),
                ("other-1.0", "project", "vendor/PKG-INFO")], start=1):
            inventory.execute("INSERT INTO folders VALUES (?, 'code', ?, 'full', ?, '[]', NULL, '[]', 0, 1, 0, 0)",
                              (number, folder, kind))
            inventory.execute("INSERT INTO files VALUES (?, ?, 0, 0, 0)", (number, path))
        assert release.distribution_handles(inventory) == {"code:library-2.0"}
    finally:
        inventory.close()
