"""Ask answers through the agents' lookup tools: search, trace both ways, and trace to a target."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import main
from lookup_fixtures import build_index


@pytest.fixture
def client(monkeypatch, tmp_path: Path) -> TestClient:
    monkeypatch.setattr(main, "LOOKUP_INDEX_FILE", build_index(tmp_path))
    monkeypatch.setattr(main, "SESSIONS_DIR", tmp_path / "sessions")
    monkeypatch.setattr(main, "API_KEY", "")
    return TestClient(main.app)


def test_query_searches_the_index_and_returns_handles_as_evidence(client, monkeypatch, tmp_path: Path) -> None:
    body = client.post("/ask", json={"question": "run_query", "mode": "query"}).json()

    assert body["status"] == "ok"
    assert body["answer"].splitlines()[:2] == ['search: "run_query"', "status: ok, 3 results"]
    assert "freshness: alpha:" in body["answer"]
    assert "alpha:app/svc.py:20" not in body["answer"]  # items are in the evidence list, not repeated
    first = body["evidence"][0]
    assert first == {
        "label": "run_query()", "handle": "alpha:app/svc.py:20", "repo": "alpha", "src": "app/svc.py",
        "loc": "L20", "kind": "code", "relation": None, "direction": None, "depth": None,
    }
    assert body["suggestions"][0] == {
        "label": "Explain run_query()", "mode": "explain", "question": "", "node_a": "alpha:app/svc.py:20",
        "node_b": None,
    }
    session = json.loads((tmp_path / "sessions" / f"{body['session_id']}.json").read_text())
    assert session["request"]["tool"] == "search"
    assert session["answer_text"].startswith('search: "run_query"')


def test_explain_traces_both_ways_and_path_traces_to_the_target(client) -> None:
    explain = client.post("/ask", json={"question": "", "mode": "explain", "node_a": "run_query"}).json()
    assert explain["subject"] == "alpha:app/svc.py:20"  # where the Map starts a line to an outside neighbour
    neighbours = {(e["label"], e["relation"], e["direction"]) for e in explain["evidence"]}
    assert ("handler()", "calls", "in") in neighbours
    assert ("helper()", "calls", "out") in neighbours

    path = client.post("/ask", json={"question": "", "mode": "path", "node_a": "handler", "node_b": "helper"}).json()
    assert [e["label"] for e in path["evidence"]] == ["handler()", "run_query()", "helper()"]
    assert [s["node_a"] for s in path["suggestions"]] == ["alpha:app/svc.py:20"]  # the step between the ends


def test_ambiguous_names_offer_each_candidate(client) -> None:
    body = client.post("/ask", json={"question": "", "mode": "explain", "node_a": "helper"}).json()

    assert body["status"] == "ambiguous"
    assert {s["node_a"] for s in body["suggestions"]} == {"alpha:app/svc.py:30", "beta:tools/client.py:9"}


def test_ask_without_an_index_says_how_to_build_it(client, monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(main, "LOOKUP_INDEX_FILE", tmp_path / "missing" / "lookup-index.sqlite3")

    response = client.post("/ask", json={"question": "anything", "mode": "query"})

    assert response.status_code == 503
    detail = response.json()["detail"]
    assert detail["code"] == "LOOKUP_INDEX_MISSING"
    assert "python -m backend.lookup index add" in detail["message"]
    assert client.post("/ask", json={"question": "", "mode": "path", "node_a": "x"}).status_code == 422
    assert client.post("/ask", json={"question": "  ", "mode": "query"}).status_code == 422
