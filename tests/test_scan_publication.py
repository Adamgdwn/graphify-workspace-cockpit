"""Verified scans publish results only after all source reads pass the metadata check."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from backend import lookup
from backend.services import business_documents as documents
from backend.services import working_copies as copies
from backend.services import working_copy_authors


def _saved_rows(database: Path) -> list[str] | None:
    if not database.exists():
        return None
    with closing(sqlite3.connect(database)) as conn:
        return list(conn.iterdump())


@pytest.mark.parametrize("command", ["documents", "copies"])
@pytest.mark.parametrize("previous_scan", [False, True])
def test_changed_metadata_discards_scan_and_stable_retry_publishes(tmp_path, monkeypatch, command, previous_scan):
    root = tmp_path / "metadata"
    root.mkdir()
    (root / "before.docx").touch()
    index = tmp_path / "index.sqlite3"
    copies.roots_path(index).write_text(json.dumps({
        "roots": [{"label": "docs", "path": str(root), "mode": "metadata"}], "agent_logs": [],
    }))
    args = ["--index", str(index), command, "scan", "--verify"]
    inventory = documents.listing_path(index) if command == "documents" else copies.inventory_path(index)
    if previous_scan:
        assert lookup.main(args) == 0
    saved_inventory, saved_index = _saved_rows(inventory), _saved_rows(index)

    # Give the candidate scan different results from the prior one. Then
    # simulate a bulk change late, during listing or copy attribution: more
    # than a background sync touches, so verification discards the scan.
    project = root / "added"
    project.mkdir()
    (project / "package.json").write_text("{}")
    module, name = (documents, "scan") if command == "documents" else (working_copy_authors, "attribute")
    original = getattr(module, name)

    def change_after_read(*args, **kwargs):
        result = original(*args, **kwargs)
        for n in range(copies.SYNC_TOLERANCE + 1):
            (root / f"during-{n}.docx").touch()
        return result

    with monkeypatch.context() as change:
        change.setattr(module, name, change_after_read)
        assert lookup.main(args) == 1
    assert _saved_rows(inventory) == saved_inventory
    assert _saved_rows(index) == saved_index

    assert lookup.main(args) == 0
    with closing(sqlite3.connect(inventory)) as conn:
        if command == "documents":
            rows = conn.execute("SELECT path FROM documents").fetchall()
            assert ("during-0.docx",) in rows
        else:
            rows = conn.execute("SELECT rel FROM folders").fetchall()
            assert ("added",) in rows


@pytest.mark.parametrize("command", ["documents", "copies"])
def test_verified_scan_refuses_to_publish_inside_its_metadata_root(tmp_path, command):
    index = tmp_path / "lookup.sqlite3"
    roots = copies.roots_path(index)
    roots.write_text(json.dumps({
        "roots": [{"label": "docs", "path": str(tmp_path), "mode": "metadata"}], "agent_logs": [],
    }))
    assert lookup.main(["--index", str(index), command, "scan", "--verify"]) == 2
    assert list(tmp_path.iterdir()) == [roots]


@pytest.mark.parametrize("command", ["documents", "copies"])
def test_a_sync_touching_one_file_during_the_scan_still_publishes(tmp_path, monkeypatch, command):
    root = tmp_path / "metadata"
    root.mkdir()
    (root / "before.docx").touch()
    index = tmp_path / "index.sqlite3"
    copies.roots_path(index).write_text(json.dumps({
        "roots": [{"label": "docs", "path": str(root), "mode": "metadata"}], "agent_logs": [],
    }))
    module, name = (documents, "scan") if command == "documents" else (working_copy_authors, "attribute")
    original = getattr(module, name)

    def sync_after_read(*args, **kwargs):
        result = original(*args, **kwargs)
        (root / "before.docx").unlink()  # OneDrive removes a file another computer deleted
        return result

    monkeypatch.setattr(module, name, sync_after_read)
    assert lookup.main(["--index", str(index), command, "scan", "--verify"]) == 0
    inventory = documents.listing_path(index) if command == "documents" else copies.inventory_path(index)
    assert inventory.exists()
