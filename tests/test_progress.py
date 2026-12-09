"""The progress check (plan slice M8): what is new and what is gone since the last check."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.routes import progress as progress_routes
from backend.services import progress
from backend.state_store import write_json_atomic
from tests.test_waste import project  # noqa: F401  (fixture)


def waste_item(project: str, path: str, kind: str = "orphan_documents", **extra) -> dict:
    return {"kind": kind, "project": project, "path": path, "what": "document", "reason": "nothing names it",
            "sure": "likely", **extra}


def waste_answer(items: list[dict], projects=("alpha",), more: int = 0, ignored: list[dict] | None = None) -> dict:
    return {"projects": [{"name": p} for p in projects], "checked_at": "2026-12-09T10:00:00+00:00",
            "kinds": [{"kind": "orphan_documents", "title": "Documents nothing names", "count": len(items),
                       "items": items, "more": more, "ignored_items": ignored or [], "ignored": len(ignored or [])}]}


def pairs_answer(**overlaps: int) -> dict:
    return {"pairs": [{"a": name.split("_")[0], "b": name.split("_")[1], "overlaps": n} for name, n in overlaps.items()],
            "within": []}


def copies_answer(*fingerprints: str) -> dict:
    return {"status": "ok", "groups": [{"fingerprint": f, "summary": f"group {f}", "needs_attention": True}
                                       for f in fingerprints]}


def snap(at: str, waste=None, pairs=None, copies=None) -> dict:
    return progress.snapshot(progress.Inputs(waste, pairs, copies), at)


def by_id(answer: dict) -> dict[str, dict]:
    return {found["id"]: found for found in answer["lists"]}


def test_new_and_gone_items_since_the_last_check():
    before = snap("2026-12-01T00:00:00+00:00", waste_answer([waste_item("alpha", "a.md"), waste_item("alpha", "b.md")]),
                  pairs_answer(x_y=5, x_z=2), copies_answer("g1", "g2"))
    now = snap("2026-12-09T00:00:00+00:00", waste_answer([waste_item("alpha", "b.md"), waste_item("alpha", "c.md")]),
               pairs_answer(x_y=3, y_z=1), copies_answer("g2"))
    answer = progress.compare(before, now)
    lists = by_id(answer)
    docs = lists["orphan_documents"]
    assert [e["title"] for e in docs["new"]] == ["alpha: c.md (document)"]
    assert [e["title"] for e in docs["gone"]] == ["alpha: a.md (document)"]
    assert (docs["before"], docs["now"]) == (2, 2)
    pairs = lists["pairs"]
    assert [e["title"] for e in pairs["new"]] == ["y and z"]
    assert [e["title"] for e in pairs["gone"]] == ["x and z"]
    assert [(e["title"], e["before"], e["now"]) for e in pairs["changed"]] == [("x and y", 5, 3)]
    assert pairs["new"][0]["link"] == "#overlaps/y/z"
    assert [e["key"] for e in lists["copy_groups"]["gone"]] == ["g1"]
    assert answer["totals"] == {"new": 2, "gone": 3, "changed": 1}
    assert answer["since"] == "2026-12-01T00:00:00+00:00" and not answer["first"]


def test_first_answer_has_no_baseline_and_lists_today():
    answer = progress.compare(None, snap("2026-12-09T00:00:00+00:00", waste_answer([waste_item("alpha", "a.md")])))
    assert answer["first"] and answer["since"] is None
    docs = by_id(answer)["orphan_documents"]
    assert docs["before"] is None and docs["now"] == 1 and docs["new"] == []
    assert progress.lines(answer)[0].startswith("progress: no check kept yet")


def test_items_of_folders_chosen_or_dropped_since_are_not_new_or_gone():
    before = snap("t1", waste_answer([waste_item("alpha", "a.md"), waste_item("old", "x.md")], projects=("alpha", "old")))
    now = snap("t2", waste_answer([waste_item("alpha", "a.md"), waste_item("fresh", "y.md")],
                                  projects=("alpha", "fresh")))
    answer = progress.compare(before, now)
    docs = by_id(answer)["orphan_documents"]
    assert docs["new"] == [] and docs["gone"] == []
    assert any("Chosen since the last check: fresh" in n for n in answer["notes"])
    assert any("No longer chosen: old" in n for n in answer["notes"])


def test_ignored_items_stay_on_the_list_and_are_marked():
    item = waste_item("alpha", "a.md")
    before = snap("t1", waste_answer([item]))
    now = snap("t2", waste_answer([], ignored=[{**item, "choice": "ignore"}]))
    docs = by_id(progress.compare(before, now))["orphan_documents"]
    assert docs["gone"] == [] and docs["now"] == 1


def test_a_list_longer_than_the_cap_is_compared_by_count_only():
    before = snap("t1", waste_answer([waste_item("alpha", "a.md")], more=10))
    now = snap("t2", waste_answer([waste_item("alpha", "b.md")]))
    docs = by_id(progress.compare(before, now))["orphan_documents"]
    assert docs["new"] == [] and docs["gone"] == [] and "count only" in docs["note"]


def test_choices_recorded_since_the_check_are_counted():
    since = "2026-12-05T00:00:00+00:00"
    choices = {"k1": {"choice": "keep", "at": "2026-12-06T00:00:00+00:00"},
               "k2": {"choice": "ignore", "at": "2026-12-04T00:00:00+00:00"}}
    pair_data = {"pairs": {"a::b": {"set_at": "2026-12-07T00:00:00+00:00",
                                    "items": {"area:x": {"decision": "take", "at": "2026-12-08T00:00:00+00:00"},
                                              "area:y": {"decision": "leave", "at": "bad"}}}}}
    reviews = {"g1": {"kind": "working_copies", "updated_at": "2026-12-06T12:00:00.123456+00:00"},
               "f1": {"kind": "overlap", "updated_at": "2026-12-06T12:00:00+00:00"}}
    assert progress.decided_since(since, choices, pair_data, reviews) == {"clean_up": 1, "overlaps": 2, "copies": 1}
    assert progress.decided_since(None, choices, pair_data, reviews) == {"clean_up": 0, "overlaps": 0, "copies": 0}


def test_store_keeps_the_baseline_and_a_short_history(tmp_path):
    store = progress.ProgressStore(tmp_path / "progress.json", write_json_atomic)
    assert store.load() == {"baseline": None, "history": []}
    for n in range(progress.MAX_HISTORY + 3):
        store.mark(snap(f"2026-12-09T00:00:{n:02d}+00:00", pairs=pairs_answer(a_b=n)))
    data = store.load()
    assert len(data["history"]) == progress.MAX_HISTORY
    assert data["history"][-1]["counts"] == {"pairs": 1}
    assert data["baseline"]["at"] == f"2026-12-09T00:00:{progress.MAX_HISTORY + 2:02d}+00:00"
    (tmp_path / "progress.json").write_text(json.dumps({"baseline": {"version": 99}, "history": "x"}), encoding="utf-8")
    assert store.load() == {"baseline": None, "history": []}


def test_routes_compare_with_the_last_marked_check_and_write_only_the_state_file(tmp_path):
    state = tmp_path / "state"
    lists = {"waste": waste_answer([waste_item("alpha", "a.md")]), "pairs": pairs_answer(x_y=2)}
    times = iter(["2026-12-08T09:00:00+00:00", "2026-12-08T10:00:00+00:00", "2026-12-09T10:00:00+00:00"])
    app = FastAPI()
    app.include_router(progress_routes.create_progress_router(lambda: progress_routes.ProgressDeps(
        inputs=lambda refresh: progress.Inputs(lists["waste"], lists["pairs"], None, ("no copy scan",)),
        store=lambda: progress.ProgressStore(state / "progress.json", write_json_atomic),
        decided=lambda since: {"clean_up": 1 if since else 0, "overlaps": 0, "copies": 0},
        now=lambda: datetime.fromisoformat(next(times)).astimezone(timezone.utc),
    )))
    client = TestClient(app)
    first = client.get("/progress").json()
    assert first["first"] and first["notes"] == ["no copy scan"]
    marked = client.post("/progress/checked").json()
    assert marked["since"] == "2026-12-08T10:00:00+00:00" and marked["totals"] == {"new": 0, "gone": 0, "changed": 0}
    lists.update(waste=waste_answer([waste_item("alpha", "b.md")]), pairs=pairs_answer(x_y=4))
    later = client.get("/progress").json()
    found = by_id(later)
    assert [e["title"] for e in found["orphan_documents"]["new"]] == ["alpha: b.md (document)"]
    assert [e["title"] for e in found["orphan_documents"]["gone"]] == ["alpha: a.md (document)"]
    assert found["pairs"]["changed"][0]["now"] == 4
    assert later["decided_since"]["clean_up"] == 1
    assert [h["at"] for h in later["history"]] == ["2026-12-08T10:00:00+00:00"]
    assert sorted(p.name for p in Path(state).iterdir()) == ["progress.json"]
    text = "\n".join(progress.lines(later))
    assert "2 new, 2 gone" not in text and "1 new, 1 gone, 1 changed" in text


def test_the_screen_and_agents_share_the_last_check(project, tmp_path, monkeypatch, capsys):
    from backend import lookup, main
    from tests.test_waste import _index, _profile

    index = _index(tmp_path, project)
    before_files = {p: p.stat().st_mtime_ns for p in project.rglob("*") if p.is_file()}
    scope_file = tmp_path / "workspace-scope.json"
    scope_file.write_text(json.dumps(_profile(project.parent, project)), encoding="utf-8")
    state = tmp_path / "state"
    files = {"WORKSPACE_SCOPE_FILE": scope_file, "WASTE_CHECK_FILE": state / "waste-check.json",
             "OVERLAP_STATUS_FILE": state / "overlap-status.json", "WASTE_CHOICES_FILE": state / "waste-choices.json",
             "SUGGESTIONS_FILE": state / "suggestions.json", "PROJECT_PAIRS_FILE": state / "project-pairs.json",
             "PROGRESS_FILE": state / "progress-checks.json"}
    for name, path in files.items():
        monkeypatch.setattr(main, name, path)
        monkeypatch.setattr(lookup, name, path)
    monkeypatch.setattr(main, "LOOKUP_INDEX_FILE", index)
    monkeypatch.setattr(main, "API_KEY", "")

    assert lookup.main(["--index", str(index), "progress", "--mark"]) == 0
    assert "kept today's lists as the last check" in capsys.readouterr().out
    response = TestClient(main.app).get("/progress")
    assert response.status_code == 200, response.text
    answer = response.json()
    assert not answer["first"] and answer["totals"] == {"new": 0, "gone": 0, "changed": 0}
    assert by_id(answer)["uncalled"]["now"] == by_id(answer)["uncalled"]["before"] > 0
    assert lookup.main(["--index", str(index), "progress"]) == 0
    assert capsys.readouterr().out.startswith(f"since the check of {answer['since'][:16].replace('T', ' ')}: 0 new")
    assert {p: p.stat().st_mtime_ns for p in project.rglob("*") if p.is_file()} == before_files


def test_progress_without_chosen_folders_still_lists_pairs_and_says_why(tmp_path, monkeypatch):
    from backend import main

    monkeypatch.setattr(main, "WORKSPACE_SCOPE_FILE", tmp_path / "missing.json")
    monkeypatch.setattr(main, "LOOKUP_INDEX_FILE", tmp_path / "no-index.sqlite")
    monkeypatch.setattr(main, "PROGRESS_FILE", tmp_path / "progress.json")
    monkeypatch.setattr(main, "API_KEY", "")
    answer = TestClient(main.app).get("/progress").json()
    assert answer["first"] and answer["lists"] == []
    assert any(n.startswith("The clean-up list is left out: No workspace folders") for n in answer["notes"])
    assert any("lookup index is not built" in n for n in answer["notes"])
