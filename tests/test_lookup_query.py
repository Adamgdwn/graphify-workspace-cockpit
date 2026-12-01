from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path

import pytest

from backend.services import lookup_index as index
from backend.services import lookup_query as lq


def _node(node_id: str, label: str, source_file: str = "", line: int | None = None, **extra) -> dict:
    node = {"id": node_id, "label": label, "source_file": source_file, "file_type": "code", **extra}
    if line is not None:
        node["source_location"] = f"L{line}"
    return node


def _link(source: str, target: str, relation: str, confidence: str = "EXTRACTED", score: float = 1.0) -> dict:
    return {"source": source, "target": target, "relation": relation, "confidence": confidence,
            "confidence_score": score}


def _write_repo(root: Path, nodes: list[dict], links: list[dict], commit: str) -> Path:
    graph_path = root / "graphify-out" / "graph.json"
    graph_path.parent.mkdir(parents=True, exist_ok=True)
    graph_path.write_text(json.dumps({
        "graph": {"graphify_version": "0.9.124"},
        "nodes": nodes,
        "links": links,
        "built_at_commit": commit,
    }))
    git = root / ".git"
    (git / "refs" / "heads").mkdir(parents=True, exist_ok=True)
    (git / "HEAD").write_text("ref: refs/heads/main\n")
    (git / "refs" / "heads" / "main").write_text(commit + "\n")
    return root


def _alpha(root: Path) -> Path:
    """Python code: a handler calls run_query, which calls helper and Store.__init__."""
    doc = {"file_type": "document"}
    heading = {"file_type": "document", "node_kind": "heading"}
    nodes = [
        _node("svc", "svc.py", "app/svc.py", 1),
        _node("store", "Store", "app/svc.py", 3),
        _node("store_init", ".__init__()", "app/svc.py", 4),
        _node("run_query", "run_query()", "app/svc.py", 20),
        _node("why", "Run a query against the store.", "app/svc.py", 21, file_type="rationale"),
        _node("helper", "helper()", "app/svc.py", 30),
        _node("api", "api.py", "app/api.py", 1),
        _node("handler", "handler()", "app/api.py", 5),
        _node("limit_a", "LIMIT", "app/api.py", 9),
        _node("timeout_a", "TIMEOUT", "app/api.py", 9),
        _node("test_file", "test_svc.py", "tests/test_svc.py", 1),
        _node("test_run", "test_run_query()", "tests/test_svc.py", 3),
        _node("std", "standard.md", "docs/standard.md", 1, **doc),
        _node("std_a", "Scope", "docs/standard.md", 3, **heading),
        _node("std_b", "Rules", "docs/standard.md", 5, **heading),
        _node("std_c", "Evidence", "docs/standard.md", 7, **heading),
        _node("other", "other.md", "docs/other.md", 1, **doc),
        _node("other_a", "Scope", "docs/other.md", 3, **heading),
        _node("other_b", "Rules", "docs/other.md", 5, **heading),
        _node("requests", "requests", external=True, file_type="concept"),
        _node("basemodel", "BaseModel"),
    ]
    links = [
        _link("svc", "store", "contains"), _link("store", "store_init", "method"),
        _link("svc", "run_query", "contains"), _link("svc", "helper", "contains"),
        _link("api", "handler", "contains"), _link("test_file", "test_run", "contains"),
        _link("why", "run_query", "rationale_for"),
        _link("handler", "run_query", "calls"),
        _link("run_query", "helper", "calls"),
        _link("run_query", "store_init", "calls", "INFERRED", 0.8),
        _link("test_run", "run_query", "calls"),
        _link("api", "svc", "imports_from"),
        _link("svc", "requests", "imports"),
        _link("store", "basemodel", "inherits"),
        _link("std", "std_a", "contains"), _link("std", "std_b", "contains"), _link("std", "std_c", "contains"),
    ]
    (root / "docs").mkdir(parents=True, exist_ok=True)
    (root / "docs" / "notes.md").write_text("not in the graph")
    return _write_repo(root, nodes, links, commit="a" * 40)


def _beta(root: Path) -> Path:
    """Another repo: calls run_query by name, has its own helper, and a copied standard."""
    heading = {"file_type": "document", "node_kind": "heading"}
    nodes = [
        _node("client", "client.py", "tools/client.py", 1),
        _node("call_alpha", "call_alpha()", "tools/client.py", 4),
        _node("helper", "helper()", "tools/client.py", 9),
        _node("run_query_ref", "run_query"),
        _node("std", "standard.md", "docs/standard.md", 1, file_type="document"),
        _node("std_c", "Evidence", "docs/standard.md", 2, **heading),
        _node("std_a", "Scope", "docs/standard.md", 4, **heading),
        _node("std_b", "Rules", "docs/standard.md", 6, **heading),
    ]
    links = [
        _link("client", "call_alpha", "contains"), _link("client", "helper", "contains"),
        _link("call_alpha", "run_query_ref", "calls"),
    ]
    return _write_repo(root, nodes, links, commit="b" * 40)


@pytest.fixture
def built(tmp_path: Path):
    db_path = tmp_path / "state" / "lookup-index.sqlite3"
    writer = index.connect(db_path)
    index.build_repo(writer, "alpha", _alpha(tmp_path / "alpha"))
    index.build_repo(writer, "beta", _beta(tmp_path / "beta"))
    writer.close()
    return db_path


@pytest.fixture
def conn(built: Path):
    connection = lq.open_index(built)
    yield connection
    connection.close()


def _handles(answer: lq.Answer) -> list[str]:
    return [item.handle for item in answer.items]


# ------------------------------------------------------------------ search


def test_search_puts_exact_names_first_then_concept_words(conn) -> None:
    exact = lq.search(conn, "run_query")
    assert exact.status == "ok"
    assert exact.items[0].handle == "alpha:app/svc.py:20"
    assert exact.items[0].symbol == "run_query()"

    concept = lq.search(conn, "queries against the store")  # stemmed: queries -> query
    assert concept.status == "ok"
    assert "alpha:app/svc.py:21" in _handles(concept)
    assert not any("at least one" in note for note in concept.notes)


def test_search_filters_and_loose_matching(conn) -> None:
    by_path = lq.search(conn, "app/svc.py")
    assert by_path.items[0].handle == "alpha:app/svc.py:1"

    only_beta = lq.search(conn, "helper", repo="beta")
    assert _handles(only_beta) == ["beta:tools/client.py:9"]

    headings = lq.search(conn, "rules", kind="heading")
    assert {item.kind for item in headings.items} == {"heading"}

    loose = lq.search(conn, "helper zebra")
    assert loose.status == "ok"
    assert any("at least one" in note for note in loose.notes)


def test_search_separates_nothing_found_from_not_indexed(conn) -> None:
    missing = lq.search(conn, "zebra")
    assert missing.status == "nothing_found"
    assert missing.items == ()
    assert missing.freshness  # says which repositories were searched

    unknown_repo = lq.search(conn, "helper", repo="gamma")
    assert unknown_repo.status == "not_indexed"
    assert "gamma" in unknown_repo.notes[0]


# ------------------------------------------------------------------- trace


def test_trace_out_and_in_with_confidence(conn) -> None:
    out = lq.trace(conn, "alpha:app/svc.py:20")
    rows = {(item.handle, item.relation, item.direction, item.confidence) for item in out.items}
    assert rows == {
        ("alpha:app/svc.py:30", "calls", "out", "EXTRACTED"),
        ("alpha:app/svc.py:4", "calls", "out", "INFERRED"),
    }
    assert "INFERRED 0.80" in out.text()
    assert "-calls->" in out.text()
    assert any("containment and rationale" in note for note in out.notes)

    callers = lq.trace(conn, "run_query", direction="in")
    assert set(_handles(callers)) == {"alpha:app/api.py:5", "alpha:tests/test_svc.py:3"}
    assert "<-calls-" in callers.text()

    why = lq.trace(conn, "run_query", direction="in", relations=["rationale_for"])
    assert _handles(why) == ["alpha:app/svc.py:21"]


def test_trace_depth_and_unresolved_references(conn) -> None:
    two_levels = lq.trace(conn, "helper", repo="alpha", direction="in", depth=2)
    by_handle = {item.handle: item for item in two_levels.items}
    assert by_handle["alpha:app/svc.py:20"].depth == 1
    assert by_handle["alpha:app/api.py:5"].depth == 2
    assert by_handle["alpha:app/api.py:5"].note == "via run_query()"

    imports = lq.trace(conn, "alpha:app/svc.py", relations=["imports"])
    assert [(item.handle, item.kind) for item in imports.items] == [("requests", "external, not indexed")]


def test_trace_path_forwards_backwards_and_across_repos(conn) -> None:
    forwards = lq.trace(conn, "handler", to="helper")
    assert forwards.status == "ok"
    assert [(item.handle, item.relation) for item in forwards.items] == [
        ("alpha:app/api.py:5", None),
        ("alpha:app/svc.py:20", "calls"),
        ("alpha:app/svc.py:30", "calls"),
    ]
    assert forwards.notes == ()

    backwards = lq.trace(conn, "alpha:app/svc.py:30", to="alpha:app/api.py:5")
    assert backwards.status == "ok"
    assert [item.direction for item in backwards.items[1:]] == ["in", "in"]
    assert "backwards" in backwards.notes[0]

    across = lq.trace(conn, "handler", to="beta:tools/client.py:4")
    assert across.status == "nothing_found"
    assert "do not cross repositories" in across.notes[0]


# -------------------------------------------------------------- resolution


def test_handles_resolve_by_line_uid_file_and_name(conn) -> None:
    assert lq.trace(conn, "alpha:app/svc.py#Store", relations=["method"]).items[0].handle == "alpha:app/svc.py:4"
    nearest = lq.trace(conn, "alpha:app/svc.py:25")  # inside run_query; line 21 is its docstring
    assert nearest.status == "ok"
    assert any("nearest symbol above" in note for note in nearest.notes)
    assert any(note.startswith("subject: alpha:app/svc.py:20") for note in nearest.notes)

    file_handle = lq.trace(conn, "alpha:app/svc.py", relations=["contains"])
    assert "alpha:app/svc.py:20" in _handles(file_handle)

    ambiguous = lq.trace(conn, "helper")
    assert ambiguous.status == "ambiguous"
    assert {item.note for item in ambiguous.items} == {"alpha:app/svc.py#helper()", "beta:tools/client.py#helper()"}

    same_line = lq.trace(conn, "alpha:app/api.py:9")
    assert same_line.status == "ambiguous"
    assert {item.note for item in same_line.items} == {"alpha:app/api.py#LIMIT", "alpha:app/api.py#TIMEOUT"}

    before_everything = lq.trace(conn, "alpha:app/svc.py:0", relations=["contains"])
    assert any(note.startswith("subject: alpha:app/svc.py:1") for note in before_everything.notes)
    assert any("start of the file" in note for note in before_everything.notes)

    with pytest.raises(ValueError):
        lq.trace(conn, "handler", direction="sideways")  # type: ignore[arg-type]


def test_unknown_handles_say_not_indexed_or_nothing_found(conn) -> None:
    unknown_repo = lq.trace(conn, "gamma:src/x.py:3")
    assert unknown_repo.status == "not_indexed"

    on_disk_only = lq.trace(conn, "alpha:docs/notes.md")
    assert on_disk_only.status == "not_indexed"
    assert "exists but is not in the graph" in on_disk_only.notes[0]

    no_file = lq.trace(conn, "alpha:docs/missing.md")
    assert no_file.status == "nothing_found"

    no_symbol = lq.trace(conn, "alpha:app/svc.py#Nope")
    assert no_symbol.status == "nothing_found"

    no_name = lq.trace(conn, "does_not_exist")
    assert no_name.status == "nothing_found"


# ------------------------------------------------------------------ impact


def test_impact_of_symbol_includes_name_matches_from_other_repos(conn) -> None:
    answer = lq.impact(conn, "run_query")
    linked = [item for item in answer.items if item.confidence != "NAME_MATCH"]
    assert {item.handle for item in linked} == {"alpha:app/api.py:5", "alpha:tests/test_svc.py:3"}
    assert all(item.note is None for item in linked)  # one subject at depth 1: nothing to add

    by_name = [item for item in answer.items if item.confidence == "NAME_MATCH"]
    assert [(item.handle, item.relation) for item in by_name] == [("beta:tools/client.py:4", "calls")]
    assert any("2 dependents in 2 files" in note for note in answer.notes)


def test_impact_of_changed_files(conn, tmp_path: Path) -> None:
    answer = lq.impact(conn, files=["app/svc.py"], repo="alpha", depth=1)
    assert answer.status == "ok"
    assert {"alpha:app/api.py:1", "alpha:app/api.py:5", "alpha:tests/test_svc.py:3"} <= set(_handles(answer))
    notes = {item.handle: item.note for item in answer.items}
    assert notes["alpha:app/api.py:1"] == "on svc.py"  # several subjects: say which one
    assert not any(handle.startswith("alpha:app/svc.py") for handle in _handles(answer))

    absolute = lq.impact(conn, files=[str(tmp_path / "alpha" / "app" / "svc.py")], depth=1)
    assert set(_handles(absolute)) == set(_handles(answer))

    unindexed = lq.impact(conn, files=["alpha:docs/notes.md"])
    assert unindexed.status == "not_indexed"
    missing = lq.impact(conn, files=["alpha:docs/missing.md"])
    assert missing.status == "nothing_found"

    with pytest.raises(ValueError):
        lq.impact(conn, "run_query", files=["app/svc.py"])


def test_impact_with_no_dependents_is_nothing_found(conn) -> None:
    answer = lq.impact(conn, "alpha:docs/standard.md")
    assert answer.status == "nothing_found"


# ---------------------------------------------------------------- findings


def test_findings_overlap_groups_files_with_identical_symbol_names(conn) -> None:
    answer = lq.findings(conn, "overlap")
    assert [(item.handle, item.note) for item in answer.items] == [
        ("alpha:docs/standard.md", "3 identical symbol names; same as beta:docs/standard.md")
    ]

    assert lq.findings(conn, "overlap", repo="beta").status == "ok"


def test_findings_gap_reports_stale_repositories(conn, tmp_path: Path) -> None:
    assert lq.findings(conn, "gap").status == "nothing_found"

    (tmp_path / "beta" / ".git" / "refs" / "heads" / "main").write_text("c" * 40 + "\n")
    graph = tmp_path / "alpha" / "graphify-out" / "graph.json"
    future = graph.stat().st_mtime + 3600
    os.utime(graph, (future, future))

    answer = lq.findings(conn, "gap")
    problems = {item.handle: item.note for item in answer.items}
    assert "HEAD is cccccccc, graph is from bbbbbbbb" in problems["beta"]
    assert "graph changed after indexing" in problems["alpha"]
    assert "rebuild the graph" in lq.search(conn, "call_alpha").freshness[0]


# ------------------------------------------------- budget, index and git state


def test_answers_fit_the_budget_and_say_when_cut(tmp_path: Path) -> None:
    nodes = [_node("big", "big.py", "big.py", 1)]
    nodes += [_node(f"f{i}", f"process_record_{i}()", "big.py", i + 2) for i in range(300)]
    links = [_link("big", f"f{i}", "contains") for i in range(300)]
    db_path = tmp_path / "index.sqlite3"
    writer = index.connect(db_path)
    index.build_repo(writer, "big", _write_repo(tmp_path / "big", nodes, links, commit="d" * 40))
    writer.close()
    conn = lq.open_index(db_path)

    answer = lq.search(conn, "process record", limit=100, budget=300)
    assert answer.truncated
    assert 0 < len(answer.items) < 100
    assert lq.estimate_tokens(answer.text()) <= 300
    assert "cut to fit 300 tokens" in answer.text()
    assert answer.as_dict()["tokens"] <= 300

    full = lq.trace(conn, "big:big.py", relations=["contains"], budget=lq.MAX_BUDGET)
    assert not full.truncated and len(full.items) == 300
    conn.close()


def test_missing_empty_or_old_index_is_not_indexed(tmp_path: Path) -> None:
    assert lq.open_index(tmp_path / "absent.sqlite3") is None
    for answer in (
        lq.search(None, "x"),
        lq.trace(None, "x"),
        lq.impact(None, "x"),
        lq.findings(None, "gap"),
    ):
        assert answer.status == "not_indexed"
        assert "no lookup index" in answer.notes[0]

    db_path = tmp_path / "empty.sqlite3"
    index.connect(db_path).close()
    conn = lq.open_index(db_path)
    assert "holds no repositories" in lq.search(conn, "x").notes[0]
    conn.close()

    writer = sqlite3.connect(db_path)
    writer.execute("UPDATE schema_info SET value = '0' WHERE key = 'schema_version'")
    writer.commit()
    writer.close()
    conn = lq.open_index(db_path)
    assert "schema 0" in lq.search(conn, "x").notes[0]
    conn.close()


def test_index_is_opened_read_only(conn) -> None:
    with pytest.raises(sqlite3.OperationalError):
        conn.execute("DELETE FROM nodes")


def test_head_commit_reads_packed_refs_and_worktrees(tmp_path: Path) -> None:
    main = tmp_path / "main"
    git = main / ".git"
    git.mkdir(parents=True)
    (git / "HEAD").write_text("ref: refs/heads/trunk\n")
    (git / "packed-refs").write_text("# pack-refs with: peeled\n" + "e" * 40 + " refs/heads/trunk\n")
    assert lq.head_commit(main) == "e" * 40

    worktree_git = git / "worktrees" / "feature"
    worktree_git.mkdir(parents=True)
    (worktree_git / "HEAD").write_text("f" * 40 + "\n")
    (worktree_git / "commondir").write_text("../..\n")
    feature = tmp_path / "feature"
    feature.mkdir()
    (feature / ".git").write_text(f"gitdir: {worktree_git}\n")
    assert lq.head_commit(feature) == "f" * 40

    assert lq.head_commit(tmp_path / "not-a-repo") is None
