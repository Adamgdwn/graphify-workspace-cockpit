"""Overlap review keyed by finding fingerprint: triage, recommendations and the chat context."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import main
from backend.services import findings as fs
from backend.services import lookup_index as index
from lookup_fixtures import build_index

CLONE = fs.Finding(
    "overlap", "token_clone", "token_clone:ab12",
    (fs.Location("alpha", "app/svc.py", 1, 9), fs.Location("beta", "lib/svc.py", 3, 11),
     fs.Location("beta", "lib/other.py", 5, 13)),
    0.7, "Extract the shared code into one module.", "a block of 20 code fingerprints in 3 files",
)


@pytest.fixture
def client(monkeypatch, tmp_path: Path) -> TestClient:
    db_path = build_index(tmp_path)
    writer = index.connect(db_path)
    fs.write_findings(writer, fs.ScanResult((CLONE,), {}, 3, 0, (), "2026-12-02T12:00:00+00:00"))
    writer.close()
    monkeypatch.setattr(main, "LOOKUP_INDEX_FILE", db_path)
    monkeypatch.setattr(main, "RECOMMENDATIONS_DIR", tmp_path / "recommendations")
    monkeypatch.setattr(main, "API_KEY", "")
    return TestClient(main.app)


def test_triage_reads_the_stored_finding_and_falls_back_without_a_model(monkeypatch, client) -> None:
    prompts: list[str] = []

    def no_model(prompt: str, model: str, timeout: int = 120) -> str:
        prompts.append(prompt)
        raise OSError("Ollama is not running")

    monkeypatch.setattr(main, "_call_ollama", no_model)
    body = client.post("/overlap/triage", json={"fingerprint": "token_clone:ab12"}).json()
    assert "Method: a copied block of code." in prompts[0]
    assert "- beta:lib/other.py:5-13" in prompts[0] and "Side B is beta:lib/svc.py:3-11 and 1 more." in prompts[0]
    assert body["verdict"] == "unknown" and body["reason"].startswith("Triage failed")
    assert "a block of 20 code fingerprints" in body["evidence_summary"]

    reply = {"verdict": "duplicate", "confidence": 0.8, "insight_kind": "waste_duplicate", "action": "Merge them."}
    monkeypatch.setattr(main, "_call_ollama", lambda *_args, **_kwargs: json.dumps(reply))
    assert client.post("/overlap/triage", json={"fingerprint": "token_clone:ab12"}).json()["verdict"] == "duplicate"


def test_unknown_fingerprints_are_404(client) -> None:
    for path in ("/overlap/triage", "/recommendations/from-overlap"):
        response = client.post(path, json={"fingerprint": "token_clone:nope"})
        assert response.status_code == 404 and "run a findings scan" in response.json()["detail"]
    assert client.post("/overlap/triage", json={"cluster_a": "a", "cluster_b": "b"}).status_code == 422


def test_recommendation_from_a_finding_keeps_its_fingerprint(client) -> None:
    triage = {"verdict": "duplicate", "confidence": 0.9, "insight_kind": "waste_duplicate", "action": "Merge them."}
    rec = client.post("/recommendations/from-overlap",
                      json={"fingerprint": "token_clone:ab12", "triage_result": triage}).json()
    assert rec["title"] == "Cut Waste: alpha:app/svc.py:1-9 ↔ beta:lib/svc.py:3-11 and 1 more"
    assert rec["overlap"]["fingerprint"] == "token_clone:ab12" and rec["overlap"]["method"] == "token_clone"
    assert rec["evidence"] == ["alpha:app/svc.py:1-9", "beta:lib/svc.py:3-11", "beta:lib/other.py:5-13"]
    assert rec["proposed_action"] == "Merge them." and rec["confidence"] == 0.9
    assert "a copied block of code" in rec["summary"]

    plain = client.post("/recommendations/from-overlap", json={"fingerprint": "token_clone:ab12"}).json()
    assert plain["proposed_action"] == CLONE.action and plain["title"].startswith("Document Relationship")


def test_chat_overlap_context_comes_from_findings(client) -> None:
    context = main._build_overlap_action_context()
    assert context.startswith("Overlap findings (ranked")
    assert "alpha:app/svc.py:1-9" in context and "Extract the shared code" in context


def test_chat_overlap_context_is_empty_without_a_scan(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(main, "LOOKUP_INDEX_FILE", tmp_path / "missing.sqlite3")
    assert main._build_overlap_action_context() == ""


def test_folder_copies_are_not_triaged(client) -> None:
    """A folder copy's locations are whole folders, some metadata-only: no overlap action may read them."""
    from backend.services import working_copies as wc

    copy = fs.Finding("overlap", fs.FOLDER_COPY, "folder_copy:cd34",
                      (fs.Location("profile", "Code/app"), fs.Location("org", "Projects/app")),
                      1.0, wc.ACTION, "2 copies of one project, matched by files")
    writer = index.connect(main.LOOKUP_INDEX_FILE)
    wc.write_copy_findings(writer, [copy])
    writer.close()
    for path in ("/overlap/triage", "/recommendations/from-overlap"):
        response = client.post(path, json={"fingerprint": "folder_copy:cd34"})
        assert response.status_code == 409 and "Working copies" in response.json()["detail"]
