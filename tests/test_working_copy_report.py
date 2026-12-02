"""The Working copies view, the owner's review and recommendations (Chunk 11, slice 11d)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import lookup, main
from backend.services import working_copies as wc
from backend.services import working_copy_report as report
from lookup_fixtures import build_index
from test_working_copies import planted  # noqa: F401  (the fixture)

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
        f"Archive {CLONE}: it matches {ALPHA}.",
        f"Fold into {ALPHA} what only {BACKUP} has: 1 file only here (notes/extra.md), 1 newer version "
        f"(src/module_1.py). Then archive {BACKUP}.",
        f"Archive {ORG}: it holds nothing {ALPHA} lacks. First compare the 10 files with the same size and another "
        f"time: the scan did not open them.",
    }
    backup = next(copy for copy in group["copies"] if copy["handle"] == BACKUP)
    assert backup["who"] == "2 changed files (no record 2)" and backup["has"].startswith("1 file only here")


def test_the_owner_marks_a_copy_current_and_dismisses_one_kept_on_purpose(client) -> None:
    fingerprint = _group(client)["fingerprint"]
    url = f"/api/working-copies/{fingerprint}"
    assert client.patch(url, json={"current_copy": BACKUP}).json()["current_copy"] == BACKUP
    group = _group(client)
    assert group["keeper"] == BACKUP and group["owner_current"] == BACKUP and _roles(group)[BACKUP] == "current"
    steps = group["next_steps"]
    assert not any(step.startswith("Choose") for step in steps)
    assert any(step.startswith(f"Fold into {BACKUP} what only {ALPHA} has: ") for step in steps)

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
    assert rec["title"] == "Fold diverged copies: Ledger backup 2026" and rec["risk"] == "medium"
    assert rec["working_copy"] == {"fingerprint": fingerprint, "status": "diverged", "keeper": BACKUP}
    assert rec["action_plan"]["canonical_target"] == f"Keep {BACKUP}"
    assert rec["action_plan"]["concrete_steps"][-1].startswith("Run `python -m backend.lookup copies scan` again")
    assert report.HANDS_OFF in rec["summary"] and rec["evidence"][0] in {ALPHA, CLONE, BACKUP, ORG}

    record = client.patch(f"/api/working-copies/{fingerprint}",
                          json={"status": "task-created", "recommendation_id": rec["id"]}).json()
    assert record["recommendation_id"] == rec["id"] and not _group(client)["needs_attention"]
    assert client.post("/recommendations/from-working-copy", json={"fingerprint": "x"}).status_code == 404


def test_before_the_first_copy_scan_the_view_says_how_to_run_it(tmp_path: Path) -> None:
    body = report.copy_report(tmp_path / "lookup-index.sqlite3", {})
    assert body["status"] == "not_scanned" and "copies scan" in body["reason"] and body["groups"] == []
    assert not wc.inventory_path(tmp_path / "lookup-index.sqlite3").exists()  # reading created nothing
