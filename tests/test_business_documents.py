"""Business documents by name (Chunk 12, slice 12a): listed without opening a file, and searchable everywhere."""

from __future__ import annotations

import builtins
import io
import json
import os
import sys
import sqlite3
from dataclasses import replace
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from urllib.parse import parse_qs, unquote, urlsplit
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import lookup, main
from backend.services import business_documents as documents
from backend.services import working_copies as wc
from backend.services.lookup_tools import SearchRequest, run_query
from lookup_fixtures import build_index
from test_lookup_surfaces import _mcp_text
from test_working_copies import _offline, _settled, _write

PROPOSAL = "org:Clients/Harbour Works/2026 Pump Station Proposal.docx"
BUDGET = "org:Finance/Budget 2027.xlsx"
LISTED = {PROPOSAL, BUDGET, "org:Clients/Harbour Works/Site photos/pump-01.jpg", "org:Templates/Proposal template.dotx"}


@pytest.mark.parametrize(("host", "folder", "viewer"), [
    ("example.sharepoint.com", "/sites/team/Shared Documents", "/sites/team/Shared%20Documents/Forms/AllItems.aspx"),
    ("example-my.sharepoint.com", "/personal/owner/Documents", "/my"),
])
def test_search_into_private_evidence_and_open(planted, monkeypatch, host, folder, viewer):
    lookup.main(["--index", str(planted["db"]), "documents", "scan"])
    monkeypatch.setattr(main, "LOOKUP_INDEX_FILE", planted["db"])
    monkeypatch.setattr(main, "API_KEY", "test-key")
    client = TestClient(main.app)
    endpoint = "/api/documents/evidence"
    maps = "/api/documents/maps"
    assert client.get(maps).status_code == 401
    assert client.post(endpoint, json={"handle": PROPOSAL}).status_code == 401
    client.headers["X-API-Key"] = "test-key"
    assert client.get(maps).json() == []
    answer = client.post("/api/graph/query", json={"tool": "search", "kind": "business", "text": "pump station"}).json()
    handle = answer["items"][0]["handle"]
    assert handle == PROPOSAL
    first = client.post(endpoint, json={"handle": handle}).json()
    assert first["edges"] == [] and first["nodes"][0]["url"] is None
    catalog = planted["db"].with_name("document-evidence.json")
    catalog.write_text(json.dumps({
        "libraries": {"org": f"https://{host}{folder}"},
        "trails": [{"title": "Proposal", "checked": "review date", "nodes": [
            {"id": "p", "title": "Proposal", "kind": "Brief", "detail": "", "document": PROPOSAL},
            {"id": "b", "title": "Budget", "kind": "Budget", "detail": "", "document": BUDGET},
            {"id": "x", "title": "Moved", "kind": "Document", "detail": "", "document": "org:missing.docx"},
        ], "edges": [{"source": "p", "target": "b", "status": "proposed", "label": "Requests", "evidence": "Section 1"}]},
            {"title": "Budget trail", "checked": "review date", "nodes": [
                {"id": "budget", "title": "Budget", "kind": "Budget", "detail": "", "document": BUDGET}
            ], "edges": []}, {"title": "No longer listed", "checked": "", "nodes": [
                {"id": "archived", "title": "Old plan", "kind": "Plan", "detail": "", "document": "org:missing.docx"}
            ], "edges": []}],
    }))
    evidence = client.post(endpoint, json={"handle": handle}).json()
    assert client.get(maps).json() == [{"title": "Proposal", "handle": PROPOSAL}, {"title": "Budget trail", "handle": BUDGET}]
    opened = urlsplit(evidence["nodes"][0]["url"])
    item_path = folder + "/" + PROPOSAL.split(":", 1)[1]
    assert opened.hostname == host
    if viewer == "/my":
        assert unquote(opened.path) == "/:w:/r" + item_path
        assert parse_qs(opened.query) == {"web": ["1"]}
    else:
        assert opened.path == viewer
        assert parse_qs(opened.query) == {"id": [item_path], "parent": [item_path.rsplit("/", 1)[0]]}
    budget_url = urlsplit(evidence["nodes"][1]["url"])
    assert budget_url.path == viewer
    assert parse_qs(budget_url.query)["id"] == [folder + "/" + BUDGET.split(":", 1)[1]]
    assert evidence["edges"][0]["status"] == "proposed" and evidence["focus"] == "p"
    assert evidence["nodes"][1]["has_related_map"]
    assert client.post(endpoint, json={"handle": BUDGET}).json()["focus"] == "budget"
    assert evidence["nodes"][2]["url"] is None and not evidence["nodes"][2]["listed"]
    assert client.post(endpoint, json={"handle": "org:missing.docx"}).status_code == 404
    catalog.write_text("{")
    assert client.get(maps).status_code == 503
    assert client.post(endpoint, json={"handle": PROPOSAL}).status_code == 503
    assert client.post("/api/graph/query", json={"tool": "search", "kind": "business", "text": "pump station"}).json() == answer


@pytest.fixture
def planted(tmp_path: Path) -> dict:
    """A metadata root of business folders, and a full root whose files are not business documents."""
    org, profile = tmp_path / "org", tmp_path / "profile"
    _write(org, {
        "Clients/Harbour Works/2026 Pump Station Proposal.docx": "proposal\n" * 300,
        "Clients/Harbour Works/~$26 Pump Station Proposal.docx": "lock",  # Office's lock file while it is open
        "Clients/Harbour Works/Site photos/pump-01.jpg": "jpeg",
        "Finance/Budget 2027.xlsx": "budget",
        "Finance/bank credentials.txt": "never listed",
        "Finance/.env": "TOKEN=never-listed",
        "Templates/Proposal template.dotx": "template",
        "Tools/script-repo/.git/config": "[core]\n",  # code, not documents
        "Tools/script-repo/README.md": "# Script\n",
        "Web/node_modules/left-pad/index.js": "module.exports = 1\n",
    })
    _write(profile, {"Code/proposal.docx": "a full root is not a business root"})
    hidden = org / "Templates" / "desktop.ini"
    if sys.platform == "win32":
        import ctypes

        hidden.write_text("[.ShellClassInfo]\n")
        ctypes.windll.kernel32.SetFileAttributesW(str(hidden), wc._HIDDEN | wc._SYSTEM)
    cloud = org / "Finance" / "Budget 2027.xlsx"
    cloud = cloud if _offline(cloud) else None
    _settled(org)
    db_path = build_index(tmp_path / "index")
    wc.roots_path(db_path).write_text(json.dumps({"roots": [
        {"label": "profile", "path": str(profile), "mode": "full"},
        {"label": "org", "path": str(org), "mode": "metadata"},
    ]}))
    return {"org": org, "cloud": cloud, "db": db_path, "listing": documents.listing_path(db_path)}


def _opening_spy(monkeypatch, root: Path) -> list[str]:
    """Record every attempt to open a file under ``root`` through Python."""
    opened: list[str] = []
    inside = os.path.normcase(str(root))

    def watch(real):
        def opener(file, *args, **kwargs):
            if isinstance(file, (str, os.PathLike)) and os.path.normcase(os.fspath(file)).startswith(inside):
                opened.append(os.fspath(file))
            return real(file, *args, **kwargs)
        return opener

    monkeypatch.setattr(builtins, "open", watch(builtins.open))
    monkeypatch.setattr(io, "open", watch(io.open))
    monkeypatch.setattr(os, "open", watch(os.open))
    return opened


def _search(db: Path, text: str, **fields) -> object:
    return run_query(SearchRequest(text=text, kind="business", **fields), db)


def test_the_scan_lists_names_only_and_opens_nothing(planted: dict, monkeypatch, capsys) -> None:
    before = _settled(planted["org"])
    opened = _opening_spy(monkeypatch, planted["org"])

    assert lookup.main(["--index", str(planted["db"]), "documents", "scan", "--verify"]) == 0

    out = capsys.readouterr().out
    assert opened == []
    assert wc.snapshot_changes(before, wc.metadata_snapshot(planted["org"])) == 0
    assert f"listed {len(LISTED)} business documents in org" in out and "1 git folders skipped" in out
    assert "1 secret-like names" in out and "org: " in out and "; 0 changed" in out
    conn = documents._open(planted["listing"])
    rows = conn.execute("SELECT root, path, cloud_only FROM documents").fetchall()
    conn.close()
    assert {f"{root}:{path}" for root, path, _ in rows} == LISTED  # no lock, dot, hidden, secret, git or full-root file
    if planted["cloud"] is not None:
        assert {f"{root}:{path}" for root, path, cloud in rows if cloud} == {BUDGET}
        assert "1 cloud-only, never opened" in out


def test_business_search_ranks_names_then_folders(planted: dict) -> None:
    assert lookup.main(["--index", str(planted["db"]), "documents", "scan"]) == 0

    answer = _search(planted["db"], "pump proposal")
    assert answer.status == "ok" and answer.items[0].handle == PROPOSAL
    assert answer.items[0].kind == "business" and "modified" in answer.items[0].note
    assert {item.handle for item in _search(planted["db"], "proposals").items} == {
        PROPOSAL, "org:Templates/Proposal template.dotx"}  # stemmed
    assert _search(planted["db"], "harbour works").items[0].handle.startswith("org:Clients/Harbour Works/")
    exact = _search(planted["db"], "budget 2027.XLSX")
    assert exact.items[0].handle == BUDGET
    if planted["cloud"] is not None:
        assert "cloud-only" in exact.items[0].note
    assert "names only" in exact.freshness[0]
    assert _search(planted["db"], "credentials").status == "nothing_found"
    assert _search(planted["db"], "script README").status == "nothing_found"
    assert _search(planted["db"], "pump", repo="org").status == "ok"
    missing = _search(planted["db"], "pump", repo="elsewhere")
    assert missing.status == "not_indexed" and "listed: org" in missing.notes[0]


def test_a_code_search_says_how_many_business_documents_match(planted: dict) -> None:
    assert lookup.main(["--index", str(planted["db"]), "documents", "scan"]) == 0
    answer = run_query(SearchRequest(text="proposal"), planted["db"])
    assert answer.notes[-1] == "2 business documents also match by name; search again with kind business"
    assert not any("business" in note for note in run_query(SearchRequest(text="proposal", repo="alpha"),
                                                             planted["db"]).notes)


def test_every_surface_gives_the_same_business_answer(planted: dict, monkeypatch, capsys) -> None:
    assert lookup.main(["--index", str(planted["db"]), "documents", "scan"]) == 0
    capsys.readouterr()
    monkeypatch.setattr(main, "LOOKUP_INDEX_FILE", planted["db"])
    monkeypatch.setattr(main, "API_KEY", "")
    api = TestClient(main.app).post("/api/graph/query", json={"tool": "search", "text": "pump", "kind": "business"})
    mcp_text, is_error = _mcp_text(planted["db"], "search", {"text": "pump", "kind": "business"})
    assert lookup.main(["--index", str(planted["db"]), "search", "pump", "--kind", "business"]) == 0
    cli_text = capsys.readouterr().out.rstrip("\n")
    assert api.status_code == 200 and not is_error
    assert api.json()["text"] == mcp_text == cli_text and PROPOSAL in cli_text


def test_before_the_first_scan_the_answer_says_how_to_build_it(tmp_path: Path) -> None:
    db_path = build_index(tmp_path)
    answer = _search(db_path, "pump")
    assert answer.status == "not_indexed" and "documents scan" in answer.notes[0]
    assert not documents.listing_path(db_path).exists()  # asking created nothing
    assert not any("business" in note for note in run_query(SearchRequest(text="run_query"), db_path).notes)


def test_without_a_metadata_root_there_is_nothing_to_list(tmp_path: Path, capsys) -> None:
    db_path = build_index(tmp_path)
    wc.roots_path(db_path).write_text(json.dumps({"roots": [{"label": "pc", "path": str(tmp_path), "mode": "full"}]}))
    assert lookup.main(["--index", str(db_path), "documents", "scan"]) == 1
    assert "no metadata root" in capsys.readouterr().err


def test_scan_changes_across_two_scans_and_catalog_updates(planted, monkeypatch):
    db, org = planted["db"], planted["org"]
    monkeypatch.setattr(main, "LOOKUP_INDEX_FILE", db)
    monkeypatch.setattr(main, "API_KEY", "test-key")
    client = TestClient(main.app)
    url = "/api/documents/changes"
    assert client.get(url).status_code == 401
    client.headers["X-API-Key"] = "test-key"
    assert client.get(url).json()["roots"] == []
    scan = ["--index", str(db), "documents", "scan", "--verify"]
    assert lookup.main(scan) == 0
    baseline = client.get(url).json()
    assert baseline["roots"][0]["previous"] is None and baseline["total"] == 0
    pilot = org / "Council Pilot"
    pilot.mkdir()
    (pilot / "Empty").mkdir()
    (pilot / "Brief.md").write_text("Test brief")
    (org / "Templates/Proposal template.dotx").unlink()
    (org / PROPOSAL.split(":", 1)[1]).write_text("Revised")
    _settled(org)
    assert lookup.main(scan) == 0
    report = client.get(url).json()
    assert report["roots"][0]["previous"] == baseline["roots"][0]["current"]
    assert report["counts"] == {"folder_added": 2, "document_added": 1, "document_modified": 1, "document_missing": 1}
    filtered = client.get(url, params={"q": "COUNCIL PILOT", "offset": 1, "limit": 1}).json()
    assert filtered["total"] == 3
    item, = filtered["items"]
    assert (item["path"], item["connections"]) == ("Council Pilot/Brief.md", [])
    handle = "org:Council Pilot/Brief.md"
    catalog = db.with_name("document-evidence.json")
    catalog.write_text(json.dumps({"trails": [{"title": "Council pilot", "checked": "Review", "nodes": [
        {"id": "plan", "title": "Brief", "kind": "Plan", "detail": "", "document": handle},
        {"id": "web", "title": "Website handover", "kind": "Source", "detail": ""}],
        "edges": [{"source": "plan", "target": "web", "label": "Possible reuse", "status": "overlap",
                   "evidence": "The brief asks whether the existing intake can be reused."}]}]}))
    item, = client.get(url, params={"q": "Brief.md"}).json()["items"]
    assert item["connections"][0]["status"] == "overlap" and item["connections"][0]["target"] == "Website handover"
    assert client.get(url + "?example=true").json()["roots"] == []
    assert client.post("/api/documents/evidence?example=true", json={"handle": handle}).status_code == 404
    catalog.write_text("{")
    assert not client.get(url).json()["catalog_available"]
    assert lookup.main(scan) == 0
    assert client.get(url).json()["total"] == 0


def test_comparison_preserves_last_result_on_incomplete_and_out_of_order_scans(planted):
    from backend.services.document_changes import change_report
    db = planted["db"]
    roots = wc.load_roots(wc.roots_path(db))
    initial = documents.scan(roots)
    with closing(documents.connect_listing(planted["listing"])) as conn:
        documents.write_listing(conn, initial)
        doc = initial.documents[0]
        second = replace(documents.scan(roots), documents=(replace(doc, cloud_only=not doc.cloud_only), *initial.documents[1:]))
        documents.write_listing(conn, second)
        latest = change_report(db, "", 0, 10)
        assert latest["counts"] == {"document_availability": 1}
        with pytest.raises(ValueError, match="newer scan"):
            documents.write_listing(conn, initial)
        incomplete = replace(second, counts=documents.DocumentCounts(unreadable=1))
        with pytest.raises(ValueError, match="Unreadable"):
            documents.write_listing(conn, incomplete)
        assert change_report(db, "", 0, 10) == latest
        new_scope = documents.scan([replace(root, exclude=frozenset(["finance"])) for root in roots])
        documents.write_listing(conn, new_scope)
        reset = change_report(db, "", 0, 10)
        assert reset["roots"][0]["previous"] is None and reset["total"] == 0


def test_previous_install_starts_comparison_without_claiming_old_folders_are_new(planted):
    from backend.services.document_changes import change_report
    db = planted["db"]
    with sqlite3.connect(planted["listing"]) as conn:
        conn.execute("CREATE TABLE listed_roots(root TEXT PRIMARY KEY, documents INTEGER NOT NULL, scanned_at TEXT NOT NULL)")
        conn.execute("INSERT INTO listed_roots VALUES ('org', 4, '2026-01-01T00:00:00+00:00')")
    assert change_report(db, "", 0, 40)["roots"][0]["legacy"]
    assert lookup.main(["--index", str(db), "documents", "scan"]) == 0
    result = change_report(db, "", 0, 40)
    assert result["roots"] and not result["roots"][0]["legacy"] and result["roots"][0]["previous"] is None
    assert result["items"] == []


def test_local_scan_button_verifies_and_preserves_report_on_failure(planted, monkeypatch):
    monkeypatch.setattr(main, "LOOKUP_INDEX_FILE", planted["db"])
    monkeypatch.setattr(main, "API_KEY", "test-key")
    client = TestClient(main.app, base_url="http://localhost:8000", client=("127.0.0.1", 5100),
                        headers={"Origin": "http://localhost:5173"})
    scan_url, report_url = "/api/documents/scan", "/api/documents/changes"
    assert client.post(scan_url, json={}).status_code == 401
    client.headers["X-API-Key"] = "test-key"
    assert client.get(report_url).json()["can_scan"]
    assert not client.get(report_url + "?example=true").json()["can_scan"]
    assert client.post(scan_url + "?example=true", json={}).status_code == 422
    assert client.post(scan_url, json={"verify": False}).status_code == 422
    assert client.post(scan_url, headers={"Origin": "https://example.org"}, json={}).status_code == 403
    assert not planted["listing"].exists()
    first = client.post(scan_url, json={}).json()
    assert first["documents"] == len(LISTED)
    assert first["text_read"] >= 1 and "text_error" not in first  # the text of local documents follows the listing
    (planted["org"] / "Council pilot").mkdir()
    _settled(planted["org"])
    assert client.post(scan_url, json={}).status_code == 200
    saved = client.get(report_url).json()
    assert saved["counts"] == {"folder_added": 1}
    monkeypatch.setattr(wc, "verification_problem", lambda *args: "org: still moving.")
    failed = client.post(scan_url, json={})
    assert failed.status_code == 409 and "verification failed" in failed.json()["detail"]
    assert client.get(report_url).json() == saved


def test_duplicate_cockpit_scan_is_rejected_while_first_finishes(planted, monkeypatch):
    from backend.routes import graph_query
    monkeypatch.setattr(main, "LOOKUP_INDEX_FILE", planted["db"])
    monkeypatch.setattr(main, "API_KEY", "")
    started, release = Event(), Event()
    def slow_scan(*args, **kwargs):
        started.set()
        assert release.wait(10)
        return documents.refresh_listing(*args, **kwargs)
    monkeypatch.setattr(graph_query, "refresh_listing", slow_scan)
    client = TestClient(main.app, base_url="http://localhost:8000", client=("127.0.0.1", 5100),
                        headers={"Origin": "http://localhost:5173"})
    with ThreadPoolExecutor() as pool:
        first = pool.submit(client.post, "/api/documents/scan", json={})
        try:
            assert started.wait(10)
            second = client.post("/api/documents/scan", json={})
            assert second.status_code == 409 and "already running" in second.json()["detail"]
        finally:
            release.set()
        assert first.result().status_code == 200
