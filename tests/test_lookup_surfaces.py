from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.server.mcpserver.exceptions import ToolError

from backend import lookup, main
from backend.services import findings as findings_store
from backend.services import lookup_index
from lookup_fixtures import alpha_repo, beta_repo, build_index

REPO_ROOT = Path(__file__).resolve().parents[1]

# The same questions, as an API body, MCP arguments and CLI arguments.
QUESTIONS = [
    ({"tool": "search", "text": "run_query"}, ("search", {"text": "run_query"}), ["search", "run_query"]),
    (
        {"tool": "trace", "handle": "run_query", "direction": "in", "depth": 2},
        ("trace", {"handle": "run_query", "direction": "in", "depth": 2}),
        ["trace", "run_query", "--direction", "in", "--depth", "2"],
    ),
    (
        {"tool": "trace", "handle": "handler", "to": "helper", "relations": ["calls"]},
        ("trace", {"handle": "handler", "to": "helper", "relations": ["calls"]}),
        ["trace", "handler", "--to", "helper", "--relations", "calls"],
    ),
    (
        {"tool": "impact", "files": ["app/svc.py"], "repo": "alpha", "budget": 300},
        ("impact", {"files": ["app/svc.py"], "repo": "alpha", "budget": 300}),
        ["impact", "--file", "app/svc.py", "--repo", "alpha", "--budget", "300"],
    ),
    ({"tool": "findings", "kind": "gap"}, ("findings", {"kind": "gap"}), ["findings", "gap"]),
    ({"tool": "search", "text": "x", "repo": "gamma"}, ("search", {"text": "x", "repo": "gamma"}),
     ["search", "x", "--repo", "gamma"]),
]


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return build_index(tmp_path)


@pytest.fixture
def client(monkeypatch, db_path: Path) -> TestClient:
    monkeypatch.setattr(main, "LOOKUP_INDEX_FILE", db_path)
    monkeypatch.setattr(main, "API_KEY", "")
    return TestClient(main.app)


def _mcp_text(db_path: Path, tool: str, arguments: dict) -> tuple[str, bool]:
    result = asyncio.run(lookup.create_mcp_server(db_path).call_tool(tool, arguments))
    return "".join(part.text for part in result.content), bool(result.is_error)


def _cli(capsys, *argv: str) -> tuple[int, str, str]:
    code = lookup.main(list(argv))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


@pytest.mark.parametrize(("body", "mcp_call", "argv"), QUESTIONS)
def test_every_surface_gives_the_same_answer(client, db_path: Path, capsys, body, mcp_call, argv) -> None:
    response = client.post("/api/graph/query", json=body)
    assert response.status_code == 200
    api_text = response.json()["text"]

    mcp_text, is_error = _mcp_text(db_path, *mcp_call)
    code, cli_text, _ = _cli(capsys, "--index", str(db_path), *argv)

    assert not is_error and code == 0
    assert mcp_text == api_text
    assert cli_text.rstrip("\n") == api_text


def test_api_returns_the_whole_answer_and_rejects_bad_requests(client) -> None:
    payload = client.post("/api/graph/query", json={"tool": "trace", "handle": "run_query"}).json()
    assert payload["status"] == "ok"
    assert {item["handle"] for item in payload["items"]} == {"alpha:app/svc.py:30", "alpha:app/svc.py:4"}
    assert payload["tokens"] <= payload["budget"]
    assert payload["freshness"]

    for bad in (
        {"tool": "delete", "handle": "x"},
        {"tool": "search", "text": ""},
        {"tool": "search", "text": "x", "budget": 50},
        {"tool": "trace", "handle": "x", "depth": 9},
        {"tool": "impact"},
        {"tool": "impact", "handle": "x", "files": ["y"]},
        {"tool": "search", "text": "x", "sql": "DROP TABLE nodes"},
    ):
        assert client.post("/api/graph/query", json=bad).status_code == 422, bad


def test_api_answers_not_indexed_when_no_index_exists(monkeypatch, tmp_path: Path) -> None:
    missing = tmp_path / "state" / "lookup-index.sqlite3"
    monkeypatch.setattr(main, "LOOKUP_INDEX_FILE", missing)
    monkeypatch.setattr(main, "API_KEY", "")
    payload = TestClient(main.app).post("/api/graph/query", json={"tool": "search", "text": "x"}).json()
    assert payload["status"] == "not_indexed"
    assert not missing.exists()  # reading never creates the index


def test_findings_endpoint_serves_the_report_and_saves_review_status(monkeypatch, client, db_path: Path,
                                                                     tmp_path: Path) -> None:
    assert client.get("/api/findings").json()["status"] == "not_indexed"

    clone = findings_store.Finding(
        "overlap", "token_clone", "token_clone:ab12",
        (findings_store.Location("alpha", "app/svc.py", 1, 9), findings_store.Location("beta", "lib/b.py", 3, 11)),
        0.7, "Extract it.", "a block")
    writer = lookup_index.connect(db_path)
    findings_store.write_findings(writer, findings_store.ScanResult(
        (clone,), {("alpha", "tests"): "pass"}, 4, 0, (), "2026-12-02T12:00:00+00:00"))
    writer.close()

    report = client.get("/api/findings").json()
    assert report["status"] == "ok" and report["overlaps"][0]["fingerprint"] == "token_clone:ab12"
    assert report["checks"] == {"alpha": {"tests": "pass"}}
    assert report["check_info"]["tests"]["default"] is True

    monkeypatch.setattr(main, "OVERLAP_STATUS_FILE", tmp_path / "overlap-status.json")
    for key in ("token_clone:ab12", "docs/a___docs/b"):  # old cluster keys can hold "/"
        saved = client.patch(f"/overlap/status/{key}", json={"status": "dismissed"})
        assert saved.status_code == 200 and saved.json()["pair_key"] == key
    assert set(client.get("/overlap/status").json()["pairs"]) == {"token_clone:ab12", "docs/a___docs/b"}


def test_api_requires_the_configured_key(monkeypatch, db_path: Path) -> None:
    monkeypatch.setattr(main, "LOOKUP_INDEX_FILE", db_path)
    monkeypatch.setattr(main, "API_KEY", "test-secret-key")
    api = TestClient(main.app)
    body = {"tool": "search", "text": "run_query"}
    assert api.post("/api/graph/query", json=body).status_code == 401
    assert api.post("/api/graph/query", json=body, headers={"x-api-key": "test-secret-key"}).status_code == 200


def test_mcp_lists_four_read_only_tools_and_reports_bad_arguments(db_path: Path) -> None:
    tools = asyncio.run(lookup.create_mcp_server(db_path).list_tools())
    assert sorted(tool.name for tool in tools) == ["findings", "impact", "search", "trace"]
    assert all(tool.annotations.read_only_hint and not tool.annotations.destructive_hint for tool in tools)

    with pytest.raises(ToolError, match="depth"):  # the message reaches the agent, unlike a crash
        _mcp_text(db_path, "trace", {"handle": "x", "depth": 9})


def test_search_rejects_unknown_kinds_with_the_list(client, db_path: Path, capsys) -> None:
    # Chunk 8: agents asked for kind "function" and were told, wrongly, that nothing exists.
    search = next(t for t in asyncio.run(lookup.create_mcp_server(db_path).list_tools()) if t.name == "search")
    assert "heading" in json.dumps(search.input_schema["properties"]["kind"])  # agents see the kinds up front
    with pytest.raises(ToolError, match="heading"):
        _mcp_text(db_path, "search", {"text": "run_query", "kind": "function"})
    assert client.post("/api/graph/query", json={"tool": "search", "text": "x", "kind": "function"}).status_code == 422
    with pytest.raises(SystemExit) as exit_info:
        _cli(capsys, "--index", str(db_path), "search", "run_query", "--kind", "function")
    assert exit_info.value.code == 2 and "heading" in capsys.readouterr().err
    assert _mcp_text(db_path, "search", {"text": "run_query", "kind": "code"})[0].startswith("search: ")


def test_mcp_server_answers_over_stdio(db_path: Path) -> None:
    """End to end: start the real server process and call it as an agent would."""

    async def session() -> tuple[str, str, bool]:
        params = StdioServerParameters(command=sys.executable, args=["-m", "backend.lookup", "--index", str(db_path),
                                                                     "mcp"], cwd=REPO_ROOT)
        async with stdio_client(params) as (read, write), ClientSession(read, write) as client:
            await client.initialize()
            tools = sorted(tool.name for tool in (await client.list_tools()).tools)
            good = await client.call_tool("search", {"text": "run_query"})
            bad = await client.call_tool("trace", {"handle": "x", "depth": 9})
            return ",".join(tools), good.content[0].text, bool(bad.is_error) and "depth" in bad.content[0].text

    tools, text, bad_reported = asyncio.run(asyncio.wait_for(session(), timeout=60))
    assert tools == "findings,impact,search,trace"
    assert text.splitlines()[2] == "alpha:app/svc.py:20  run_query()  [code]"
    assert bad_reported


def test_cli_index_commands_add_refresh_list_and_remove(tmp_path: Path, capsys) -> None:
    db = str(tmp_path / "state" / "index.sqlite3")
    alpha = alpha_repo(tmp_path / "alpha")
    beta = beta_repo(tmp_path / "beta")

    assert _cli(capsys, "--index", db, "index", "add", str(alpha))[1].startswith("alpha: ")
    assert _cli(capsys, "--index", db, "index", "add", str(beta), "--name", "docs")[0] == 0
    code, out, _ = _cli(capsys, "--index", db, "index", "list")
    assert code == 0 and [line.split(":")[0] for line in out.splitlines()] == ["alpha", "docs"]

    code, out, _ = _cli(capsys, "--index", db, "index", "refresh")
    assert code == 0 and len(out.splitlines()) == 2
    code, _, err = _cli(capsys, "--index", db, "index", "refresh", "nowhere")
    assert code == 1 and "not in the index" in err

    code, _, err = _cli(capsys, "--index", db, "index", "add", str(tmp_path / "empty"))
    assert code == 1 and "not indexed" in err

    assert _cli(capsys, "--index", db, "index", "remove", "docs")[0] == 0
    assert _cli(capsys, "--index", db, "index", "remove", "docs")[0] == 1
    assert "docs" not in _cli(capsys, "--index", db, "index", "list")[1]


def test_cli_process_prints_the_api_text_byte_for_byte(client, db_path: Path) -> None:
    """A real process: on Windows the console would otherwise turn line endings into CRLF."""
    completed = subprocess.run(
        [sys.executable, "-m", "backend.lookup", "--index", str(db_path), "trace", "run_query", "--direction", "in"],
        cwd=REPO_ROOT, capture_output=True, check=True,
    )
    api_text = client.post("/api/graph/query", json={"tool": "trace", "handle": "run_query", "direction": "in"}).json()
    assert completed.stdout.decode("utf-8") == api_text["text"] + "\n"


def test_cli_queries_validate_and_print_json(db_path: Path, capsys) -> None:
    code, _, err = _cli(capsys, "--index", str(db_path), "impact")
    assert code == 2 and "either handle or files" in err

    code, out, _ = _cli(capsys, "--index", str(db_path), "search", "run_query", "--json")
    payload = json.loads(out)
    assert code == 0 and payload["status"] == "ok" and payload["text"].startswith("search: ")
