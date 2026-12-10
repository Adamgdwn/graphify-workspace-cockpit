"""The clean-up list (plan slice M6): each kind of waste, its kept answer and its surfaces."""

from __future__ import annotations

import json
import os
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import main
from backend.services import lookup_index as li
from backend.services import waste
from backend.services import working_copies as wc
from backend.workspace_scope import DEFAULT_EXCLUDE_PATTERNS

OLD = int(time.time()) - 200 * 86400  # older than waste.OLD_DAYS


def _write(root: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")


def _git(root: Path, *args: str, when: int | None = None) -> str:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.com"}
    if when:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = f"{when} +0000"
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True, env=env).stdout


def _profile(root: Path, *chosen: Path) -> dict:
    return {"root": str(root), "profile_name": "Test", "included_paths": [str(c) for c in chosen],
            "excluded_paths": [], "exclude_patterns": list(DEFAULT_EXCLUDE_PATTERNS), "signal": {}}


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "projects" / "service-desk"
    _write(root, {
        ".gitignore": "*.log\n",
        "README.md": "# Service desk\n\nSee docs/visit-plan.md and docs/Pricing Notes.md.\n",
        "docs/visit-plan.md": "# Visit plan\n",
        "docs/Pricing Notes.md": "# Pricing\n",
        "docs/old-handoff.md": "# Handoff\n",  # nothing names it, unchanged for 200 days
        "docs/adr-template.md": "# Template\n",  # templates are copied, not named
        "tests/fixtures/sample.md": "# Sample\n",  # test data is not checked
        "src/app.py": "from src.billing import charge\nfrom src import helpers\n\ncharge()\nhelpers.used_helper()\n",
        "src/billing.py": "def charge():\n    return 1\n",
        "src/helpers.py": (
            "def used_helper():\n    return 2\n\n\n"
            "def lonely_helper():\n    return 3\n\n\n"
            "@router.get('/x')\ndef routed_endpoint():\n    return 4\n\n\n"
            "class Box:\n    def public(self):\n        return 5\n\n    def _hidden_step(self):\n        return 6\n"
        ),
        "src/forgotten_module.py": "VALUE = 1\n",  # nothing imports it
        "tests/test_billing.py": "from src.billing import charge\n\n\ndef test_charge():\n    assert charge() == 1\n",
        "graphify-out/graph.json": "{}" * 50,
        "dist/bundle.js": "var a = 1;\n",
        "src/__pycache__/app.cpython-312.pyc": "compiled",
        "logs/run.log": "a run\n",  # ignored by .gitignore, added with --force below
    })
    _git(root, "init", "-q", "-b", "main")
    _git(root, "add", "-A")
    _git(root, "add", "-f", "logs/run.log")
    _git(root, "commit", "-q", "-m", "first", when=OLD)
    _write(root, {"docs/new-notes.md": "# Not committed yet\n"})
    return root


def _index(tmp_path: Path, root: Path) -> Path:
    """A lookup index holding the project's functions, as Graphify would list them."""
    db = tmp_path / "state" / "lookup-index.sqlite3"
    conn = li.connect(db)
    conn.execute("INSERT INTO repos (repo_id, name, root, graph_path) VALUES (1, 'service-desk', ?, 'g.json')",
                 (str(root),))
    conn.execute("INSERT INTO repo_meta VALUES (1, NULL, '0.9', 'x', 0, '2026-12-01T00:00:00+00:00', 0, 0, 0, 0)")
    functions = [("charge()", "src/billing.py", 1), ("used_helper()", "src/helpers.py", 1),
                 ("lonely_helper()", "src/helpers.py", 5), ("routed_endpoint()", "src/helpers.py", 10),
                 (".public()", "src/helpers.py", 15), ("._hidden_step()", "src/helpers.py", 18),
                 ("test_charge()", "tests/test_billing.py", 4), ("gone_function()", "src/billing.py", 9)]
    for number, (label, path, line) in enumerate(functions, start=1):
        conn.execute("INSERT INTO nodes (node_id, repo_id, uid, graph_id, symbol, label, path, line, file_type) "
                     "VALUES (?, 1, ?, ?, ?, ?, ?, ?, 'code')", (number, f"u{number}", f"g{number}", label, label,
                                                                  path, line))
    conn.close()
    return db


def _check(tmp_path: Path, root: Path, report: dict | None = None, roots: list | None = None) -> dict:
    conn = li.connect(_index(tmp_path, root))
    try:
        return waste.check(_profile(root.parent, root), conn, report or {"status": "ok", "groups": []}, roots or [])
    finally:
        conn.close()


def _kind(result: dict, kind: str) -> list[dict]:
    return next(k for k in result["kinds"] if k["kind"] == kind)["items"]


def test_committed_build_output_is_grouped_by_folder_with_how_sure(project, tmp_path) -> None:
    items = {i["path"]: i for i in _kind(_check(tmp_path, project), "generated")}
    assert items["graphify-out/"]["sure"] == "sure" and "Graphify's graph build" in items["graphify-out/"]["reason"]
    assert items["src/__pycache__/"]["sure"] == "sure"
    assert items["dist/"]["sure"] == "likely" and "publish from it on purpose" in items["dist/"]["reason"]
    assert items["logs/"]["sure"] == "likely" and ".gitignore leaves these out" in items["logs/"]["reason"]
    assert items["logs/"]["examples"] == ["logs/run.log"] and items["logs/"]["files"] == 1


def test_documents_nothing_names_skip_standard_files_templates_and_test_data(project, tmp_path) -> None:
    items = {i["path"]: i for i in _kind(_check(tmp_path, project), "orphan_documents")}
    assert set(items) == {"docs/old-handoff.md", "docs/new-notes.md"}  # names with spaces count as named
    assert items["docs/old-handoff.md"]["sure"] == "likely"  # unchanged for 200 days
    assert items["docs/new-notes.md"]["sure"] == "worth a look" and "not committed" in items["docs/new-notes.md"]["reason"]


def test_code_files_nothing_names_skip_entry_points_and_tests(project, tmp_path) -> None:
    items = _kind(_check(tmp_path, project), "orphan_code")
    assert [i["path"] for i in items] == ["src/forgotten_module.py"]


def test_functions_nothing_calls_are_only_worth_a_look(project, tmp_path) -> None:
    result = _check(tmp_path, project)
    items = _kind(result, "uncalled")
    # used ones, a decorated endpoint, a public method, a test and one gone since the index was built stay out
    assert [(i["what"], i["line"]) for i in items] == [("lonely_helper()", 5), ("_hidden_step()", 18)]
    assert {i["sure"] for i in items} == {"worth a look"}
    notes = next(k for k in result["kinds"] if k["kind"] == "uncalled")["notes"]
    assert any("index built 2026-12-01" in note for note in notes)


def test_extra_worktrees_are_ranked_by_what_could_be_lost(project, tmp_path) -> None:
    _git(project, "branch", "merged-work")
    _git(project, "worktree", "add", "-q", str(tmp_path / "wt-clean"), "merged-work")
    _git(project, "worktree", "add", "-q", "-b", "open-work", str(tmp_path / "wt-busy"))
    _write(tmp_path / "wt-busy", {"draft.md": "unsaved\n"})
    items = _kind(_check(tmp_path, project), "copies")
    assert [(Path(i["path"]).name, i["sure"], i["holds_work"]) for i in items] == [
        ("wt-busy", "worth a look", True), ("wt-clean", "sure", False)]
    assert "1 uncommitted change" in items[0]["reason"]


def test_copy_groups_touching_the_chosen_folders_are_listed_and_the_rest_counted(project, tmp_path) -> None:
    roots = [wc.Root("home", tmp_path, "full")]
    rel = project.relative_to(tmp_path).as_posix()
    report = {"status": "ok", "groups": [
        {"fingerprint": "f1", "status": "diverged", "summary": "Diverged", "keeper": f"home:{rel}",
         "copies": [{"handle": f"home:{rel}"}, {"handle": "home:elsewhere/copy", "unpushed": 2}]},
        {"fingerprint": "f2", "status": "stale copies", "summary": "Stale", "keeper": "home:other/a",
         "copies": [{"handle": "home:other/a"}, {"handle": "home:other/b"}]},
        {"fingerprint": "f3", "status": "in step", "summary": "Same", "keeper": f"home:{rel}", "review_status": "dismissed",
         "copies": [{"handle": f"home:{rel}"}]},
    ]}
    result = _check(tmp_path, project, report, roots)
    items = _kind(result, "copies")
    assert [(i["link"], i["sure"], i["holds_work"]) for i in items] == [("#findings", "worth a look", True)]
    notes = next(k for k in result["kinds"] if k["kind"] == "copies")["notes"]
    assert notes == ["1 more copy group lie outside the chosen folders; see Stale copies."]


def test_nothing_is_written_into_the_project(project, tmp_path) -> None:
    before = sorted((p.as_posix(), p.stat().st_mtime_ns) for p in project.rglob("*"))
    _check(tmp_path, project)
    assert sorted((p.as_posix(), p.stat().st_mtime_ns) for p in project.rglob("*")) == before


def test_cloud_only_files_are_never_opened(project, tmp_path, monkeypatch) -> None:
    real_attrs = wc.stat_attrs
    cloud = (project / "docs" / "old-handoff.md").stat().st_size + 1000
    (project / "docs" / "cloud.md").write_text("x" * cloud, encoding="utf-8")
    monkeypatch.setattr(wc, "stat_attrs", lambda st: real_attrs(st) | (wc._OFFLINE if st.st_size == cloud else 0))
    opened: list[str] = []
    real_read_bytes = Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes", lambda self: opened.append(self.name) or real_read_bytes(self))
    _check(tmp_path, project)
    assert "cloud.md" not in opened and "old-handoff.md" in opened


def test_the_answer_is_kept_for_an_hour(tmp_path: Path) -> None:
    cache = tmp_path / "waste.json"
    runs: list[int] = []
    clock = [datetime(2026, 12, 9, 12, tzinfo=timezone.utc)]

    def ask(profile, **kw):
        return waste.saved_check(profile, tmp_path / "index", {}, cache,
                                 lambda path, data: path.write_text(json.dumps(data), encoding="utf-8"),
                                 now=lambda: clock[0], compute=lambda: runs.append(1) or {"total": len(runs)}, **kw)

    assert ask({"root": "a"})["total"] == 1
    clock[0] += timedelta(minutes=59)
    assert ask({"root": "a"})["total"] == 1
    assert ask({"root": "a"}, refresh=True)["total"] == 2
    assert ask({"root": "b"})["total"] == 3
    clock[0] += timedelta(hours=1)
    assert ask({"root": "b"})["total"] == 4


def test_two_screens_asking_together_work_the_answer_out_once(tmp_path: Path) -> None:
    import threading

    cache = tmp_path / "waste.json"
    runs: list[int] = []
    started = threading.Event()

    def slow():
        runs.append(1)
        started.set()
        time.sleep(0.5)
        return {"total": len(runs)}

    def ask(answers):
        answers.append(waste.saved_check({"root": "a"}, tmp_path / "index", {}, cache,
                                         lambda path, data: path.write_text(json.dumps(data), encoding="utf-8"),
                                         compute=slow))

    answers: list[dict] = []
    first = threading.Thread(target=ask, args=(answers,))
    first.start()
    started.wait(5)
    second = threading.Thread(target=ask, args=(answers,))
    second.start()
    first.join(10)
    second.join(10)

    assert runs == [1]
    assert [answer["total"] for answer in answers] == [1, 1]


def test_a_name_counts_only_as_a_whole_word_in_another_file() -> None:
    texts = waste.Texts({
        "src/utils.py": "def helper(): pass  # utils",
        "src/app.py": "from myutils import x\nimport report_builder",
        "docs/My Notes.md": "see Release%20Plan.md",
        "docs/Release Plan.md": "plan",
        "src/report_builder.py": "",
    }, 0)

    assert not texts.named_elsewhere(["utils.py", "utils"], "src/utils.py")  # only inside "myutils"
    assert texts.named_elsewhere(["report_builder.py", "report_builder"], "src/report_builder.py")
    assert texts.named_elsewhere(["Release Plan.md", "Release%20Plan.md"], "docs/Release Plan.md")
    assert not texts.named_elsewhere(["My Notes.md", "My%20Notes.md"], "docs/My Notes.md")
    assert texts.named_elsewhere(["def helper"], "src/app.py")  # words in no file name: the whole block is read


def test_the_screen_and_agents_get_the_same_answer(project, tmp_path, monkeypatch, capsys) -> None:
    from backend import lookup

    index = _index(tmp_path, project)
    scope_file = tmp_path / "workspace-scope.json"
    scope_file.write_text(json.dumps(_profile(project.parent, project)), encoding="utf-8")
    cache = tmp_path / "state" / "waste-check.json"
    reviews = tmp_path / "state" / "overlap-status.json"
    monkeypatch.setattr(main, "WORKSPACE_SCOPE_FILE", scope_file)
    monkeypatch.setattr(main, "WASTE_CHECK_FILE", cache)
    monkeypatch.setattr(main, "LOOKUP_INDEX_FILE", index)
    monkeypatch.setattr(main, "OVERLAP_STATUS_FILE", reviews)
    monkeypatch.setattr(main, "WASTE_CHOICES_FILE", tmp_path / "state" / "waste-choices.json")
    monkeypatch.setattr(main, "SUGGESTIONS_FILE", tmp_path / "state" / "suggestions.json")
    monkeypatch.setattr(main, "API_KEY", "")
    response = TestClient(main.app).get("/waste")
    assert response.status_code == 200, response.text
    answer = response.json()
    assert [k["kind"] for k in answer["kinds"]] == list(waste.KINDS) and answer["total"] == 9

    monkeypatch.setattr(lookup, "WORKSPACE_SCOPE_FILE", scope_file)
    monkeypatch.setattr(lookup, "WASTE_CHECK_FILE", cache)
    monkeypatch.setattr(lookup, "OVERLAP_STATUS_FILE", reviews)
    monkeypatch.setattr(lookup, "WASTE_CHOICES_FILE", tmp_path / "state" / "waste-choices.json")
    monkeypatch.setattr(lookup, "SUGGESTIONS_FILE", tmp_path / "state" / "suggestions.json")
    assert lookup.main(["--index", str(index), "waste", "--kind", "uncalled"]) == 0
    text = capsys.readouterr().out
    assert text.startswith("waste in the chosen folders (service-desk): 9 items")
    assert "worth a look: service-desk src/helpers.py:5 lonely_helper(): Defined here" in text
    assert "[generated]" not in text
    assert f"checked {answer['checked_at'][:16].replace('T', ' ')}" in text  # the kept answer


def test_the_screen_says_when_no_folders_are_saved(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(main, "WORKSPACE_SCOPE_FILE", tmp_path / "missing.json")
    monkeypatch.setattr(main, "API_KEY", "")
    response = TestClient(main.app).get("/waste")
    assert response.status_code == 404
    assert "Choose them on Scope" in response.json()["detail"]
