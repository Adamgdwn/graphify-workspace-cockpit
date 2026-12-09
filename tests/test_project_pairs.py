"""Project pairs (plan slice M5): how two projects relate, what lines up, what is missing, and the notes."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from backend.services import lookup_index as index
from backend.services import project_pairs as pp
from backend.state_store import write_json_atomic

SHARED = "export function shared(total: number) {\n  return total * 2;\n}\n" * 4


def _git(root: Path, *args: str, when: str | None = None) -> str:
    env = {**os.environ}
    if when:
        env.update(GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)
    done = subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", "-C", str(root), *args],
                          check=True, capture_output=True, env=env)
    return done.stdout.decode()


def _write(root: Path, files: dict[str, str | bytes]) -> None:
    for rel, content in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8", newline="\n")


def _commit(root: Path, files: dict[str, str | bytes], message: str, when: str) -> None:
    _write(root, files)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", message, when=when)


@pytest.fixture
def copied(tmp_path: Path) -> dict:
    """An old project and a new one cloned from it; each carried on differently after the split."""
    old, new = tmp_path / "old", tmp_path / "new"
    old.mkdir()
    _git(old, "init", "-q", "-b", "main")
    _commit(old, {
        "src/lib/shared.ts": SHARED,
        "src/lib/keeper-edits.ts": "export const keeper = 1;\n",
        "src/lib/old-edits.ts": "export const old = 1;\n",
        "src/lib/both-edit.ts": "export const both = 1;\n",
        "src/lib/move-me.ts": "export const travels = 'far';\n" * 3,
        "docs/notes.md": "# Notes\n\nShared notes.\n",
    }, "first", "2026-01-01T10:00:00")
    subprocess.run(["git", "clone", "-q", str(old), str(new)], check=True, capture_output=True)
    # After the split, the new project: three commits of its own.
    _commit(new, {"src/lib/keeper-edits.ts": "export const keeper = 2;\n",
                  "src/lib/both-edit.ts": "export const both = 'new';\n"}, "keeper edits", "2026-02-01T10:00:00")
    (new / "src/core").mkdir(parents=True)
    _git(new, "mv", "src/lib/move-me.ts", "src/core/moved.ts")
    _commit(new, {"src/lib/late.ts": "export const late = 'keeper';\n",
                  "src/lib/late2.ts": "export const late2 = 'keeper, later';\n"}, "move and late", "2026-02-02T10:00:00")
    _commit(new, {"docs/2026-10-01-plan.md": "# Plan\n\nThe engage room is deferred until the client asks.\n",
                  "docs/2026-09-01-older.md": "# Older\n\nThe engage page came from the old project.\n"},
            "plan", "2026-02-03T10:00:00")
    # The old project: one commit of its own, after the split.
    _commit(old, {
        "src/lib/old-edits.ts": "export const old = 2;\n",
        "src/lib/both-edit.ts": "export const both = 'old';\n",
        "src/app/engage/page.tsx": "export default function Engage() {\n  return null;\n}\n",
        "src/app/engage/actions.ts": "export async function act() {}\n",
        "src/lib/stray.ts": "export const stray = true;\n",
        "src/lib/late.ts": "export const late = 'old, after the keeper';\n",
    }, "old carries on", "2026-03-01T10:00:00")
    _git(old, "commit", "-q", "--allow-empty", "-m", "nothing", when="2026-01-15T10:00:00")
    _commit(old, {"src/lib/late2.ts": "export const late2 = 'old, earlier';\n"}, "late2", "2026-01-20T10:00:00")
    return {"old": old, "new": new}


def _index(tmp_path: Path, repos: dict[str, Path]):
    conn = index.connect(tmp_path / "state" / "lookup-index.sqlite3")
    for name, root in repos.items():
        conn.execute("INSERT INTO repos(name, root, graph_path) VALUES (?, ?, ?)", (name, str(root), "graph.json"))
    return conn


def _finding(conn, fingerprint: str, method: str, score: float, *places: tuple[str, str]) -> None:
    cur = conn.execute("INSERT INTO findings(fingerprint, kind, method, score, action, detail) "
                       "VALUES (?, 'overlap', ?, ?, '', '')", (fingerprint, method, score))
    for position, (repo, path) in enumerate(places):
        conn.execute("INSERT INTO finding_locations(finding_id, position, repo, path, start_line, end_line) "
                     "VALUES (?, ?, ?, ?, 1, 2)", (cur.lastrowid, position, repo, path))


def _store(tmp_path: Path) -> pp.DecisionStore:
    return pp.DecisionStore(tmp_path / "state" / "project-pairs.json", write_json_atomic)


# ------------------------------------------------------------------ areas


@pytest.mark.parametrize(("path", "area"), [
    ("src/app/(dashboard)/reports/page.tsx", "reports"),
    ("src/app/engage/[engagementId]/page.tsx", "engage"),
    ("src/lib/relationship/types.ts", "relationship"),
    ("src/lib/env.ts", "src/lib"),
    ("src/app/api/public/v1/inquiries/route.ts", "api/public"),
    ("tests/e2e/flow.spec.ts", "tests/e2e"),
    ("tests/foo.test.ts", "tests"),
    ("docs/2026-08-07-bundle/packets/c1.md", "docs/2026-08-07-bundle"),
    ("backend/services/findings.py", "backend/services"),
    ("README.md", "(top level)"),
    ("supabase/migrations/001.sql", "supabase"),
])
def test_area_of_names_the_feature_not_the_container(path: str, area: str) -> None:
    assert pp.area_of(path) == area


# --------------------------------------------------------- a copied pair


def test_copied_pair_suggests_the_keeper_and_sorts_every_file(tmp_path: Path, copied: dict) -> None:
    conn = _index(tmp_path, {"new": copied["new"], "old": copied["old"]})
    answer = pp.pair_detail(conn, _store(tmp_path), "old", "new")

    relation = answer["relation"]
    assert (relation["detected"], relation["kind"], relation["keeper"], relation["retiring"]) == (
        "copied", "replaces", "new", "old")
    assert relation["own_commits"] == {"new": 3, "old": 3}
    assert relation["split"]["subject"] == "first"

    states = {**{p: "only_in_retiring" for g in answer["gaps"] for p in (f["path"] for f in g["files"])},
              **{c["path"]: c["state"] for c in answer["changes_left_behind"]}}
    assert states["src/lib/old-edits.ts"] == "left_behind_change"  # only the old side changed it
    assert states["src/lib/both-edit.ts"] == "changed_in_both"
    assert states["src/lib/late.ts"] == "left_behind_change"  # no ancestor: the old side changed it last
    assert "src/lib/late2.ts" not in states  # the keeper changed it last
    assert answer["lines_up"]["by_state"] == {"same": 2, "moved": 1, "newer_in_keeper": 2}


def test_keeper_is_the_side_with_more_work_since_the_split(tmp_path: Path, copied: dict) -> None:
    _commit(copied["new"], {"src/lib/extra.ts": "export const extra = 1;\n"}, "more", "2026-04-01T10:00:00")
    conn = _index(tmp_path, {"new": copied["new"], "old": copied["old"]})
    relation = pp.pair_detail(conn, _store(tmp_path), "new", "old")["relation"]
    assert relation["keeper"] == "new"
    assert "new has 4 commits of its own and old has 3" in relation["why"]


def test_gaps_group_by_area_with_mentions_from_the_keepers_documents(tmp_path: Path, copied: dict) -> None:
    conn = _index(tmp_path, {"new": copied["new"], "old": copied["old"]})
    gaps = {g["area"]: g for g in pp.pair_detail(conn, _store(tmp_path), "old", "new")["gaps"]}

    engage = gaps["engage"]
    assert (engage["kind"], engage["files_count"], engage["in_keeper"], engage["category"]) == ("missing", 2, 0, "code")
    assert [m["path"] for m in engage["mentions"]] == ["docs/2026-10-01-plan.md", "docs/2026-09-01-older.md"]
    assert engage["mentions"][0]["line"] == 3

    lib = gaps["src/lib"]
    assert lib["kind"] == "partly" and [f["path"] for f in lib["files"]] == ["src/lib/stray.ts"]


def test_a_distinctive_file_name_elsewhere_in_the_keeper_is_noted(tmp_path: Path, copied: dict) -> None:
    _commit(copied["new"], {"src/core/stray.ts": "export const stray = 'rewritten';\n"}, "stray", "2026-04-02T10:00:00")
    conn = _index(tmp_path, {"new": copied["new"], "old": copied["old"]})
    gaps = {g["area"]: g for g in pp.pair_detail(conn, _store(tmp_path), "old", "new")["gaps"]}
    assert gaps["src/lib"]["files"][0]["same_name_in_keeper"] == ["src/core/stray.ts"]


def test_stored_overlap_findings_show_where_a_missing_file_partly_lives(tmp_path: Path, copied: dict) -> None:
    conn = _index(tmp_path, {"new": copied["new"], "old": copied["old"]})
    _finding(conn, "token_clone:1", "token_clone", 0.8, ("old", "src/app/engage/page.tsx"), ("new", "src/lib/shared.ts"))
    gaps = {g["area"]: g for g in pp.pair_detail(conn, _store(tmp_path), "old", "new")["gaps"]}
    page = next(f for f in gaps["engage"]["files"] if f["path"].endswith("page.tsx"))
    assert page["similar_in_keeper"] == [{"path": "src/lib/shared.ts", "method": "token_clone", "score": 0.8}]


def test_line_endings_do_not_make_a_file_differ(tmp_path: Path, copied: dict) -> None:
    _write(copied["old"], {"docs/notes.md": b"# Notes\r\n\r\nShared notes.\r\n", "scratch.md": "local only\n"})
    conn = _index(tmp_path, {"new": copied["new"], "old": copied["old"]})
    local = pp.pair_detail(conn, _store(tmp_path), "old", "new")["local"]["old"]
    assert (local["matches_compared"], local["differs_count"]) == (1, 0)
    assert [f["path"] for f in local["only_here"]] == ["scratch.md"]


def test_a_copy_behind_its_upstream_is_compared_at_the_upstream(tmp_path: Path, copied: dict) -> None:
    down = tmp_path / "down"
    subprocess.run(["git", "clone", "-q", str(copied["new"]), str(down)], check=True, capture_output=True)
    _commit(copied["new"], {"src/lib/extra.ts": "export const extra = 1;\n"}, "more", "2026-04-01T10:00:00")
    _git(down, "fetch", "-q")
    ref = pp.compared_ref(down)
    assert (ref.name, ref.behind, ref.ahead) == ("origin/main", 1, 0)
    assert ref.commit == _git(copied["new"], "rev-parse", "HEAD").strip()


# ------------------------------------------------- the owner's choices


def test_owner_can_mark_a_pair_separate_or_choose_the_other_keeper(tmp_path: Path, copied: dict) -> None:
    conn = _index(tmp_path, {"new": copied["new"], "old": copied["old"]})
    store = _store(tmp_path)

    store.set_relation("old", "new", "replaces", "old")
    turned = pp.pair_detail(conn, store, "new", "old")
    assert (turned["relation"]["keeper"], turned["relation"]["set_by_owner"]) == ("old", True)
    # Only the new project's two plan documents are missing from the old one; its moved file is not.
    assert [(g["area"], g["files_count"]) for g in turned["gaps"]] == [("docs", 2)]

    store.set_relation("old", "new", "separate", None)
    assert pp.pair_detail(conn, store, "new", "old")["relation"]["kind"] == "separate"

    store.set_relation("old", "new", None, None)
    assert pp.pair_detail(conn, store, "new", "old")["relation"]["keeper"] == "new"


def test_decisions_are_kept_per_pair_and_item(tmp_path: Path, copied: dict) -> None:
    conn = _index(tmp_path, {"new": copied["new"], "old": copied["old"]})
    store = _store(tmp_path)
    store.set_decision("new", "old", "area:engage", "take", "  bring the room across  ")
    store.set_decision("old", "new", "file:src/lib/old-edits.ts", "leave")

    answer = pp.pair_detail(conn, store, "old", "new")
    engage = next(g for g in answer["gaps"] if g["area"] == "engage")
    assert (engage["decision"]["decision"], engage["decision"]["note"]) == ("take", "bring the room across")
    left = next(c for c in answer["changes_left_behind"] if c["path"] == "src/lib/old-edits.ts")
    assert left["decision"]["decision"] == "leave"
    assert answer["decided"] == 2

    store.set_decision("old", "new", "area:engage", None)
    assert pp.pair_detail(conn, store, "old", "new")["decided"] == 1


def test_bad_choices_are_refused(tmp_path: Path) -> None:
    store = _store(tmp_path)
    with pytest.raises(pp.PairError):
        store.set_relation("a", "b", "replaces", "c")
    with pytest.raises(pp.PairError):
        store.set_decision("a", "b", "area:x", "delete")  # type: ignore[arg-type]


# ----------------------------------------------- separate projects, lists


def test_separate_projects_show_their_shared_findings_by_area(tmp_path: Path) -> None:
    conn = _index(tmp_path, {"alpha": tmp_path / "alpha", "beta": tmp_path / "beta"})
    _finding(conn, "exact_file:1", "exact_file", 1.0, ("alpha", "docs/standards/rule.md"), ("beta", "docs/standards/rule.md"))
    _finding(conn, "exact_file:2", "exact_file", 1.0, ("alpha", "docs/standards/two.md"), ("beta", "x/two.md"))
    _finding(conn, "token_clone:3", "token_clone", 0.6, ("alpha", "src/lib/q.ts"), ("beta", "lib/q.ts"))
    _finding(conn, "exact_file:4", "exact_file", 1.0, ("alpha", "a.md"), ("gamma", "a.md"))

    areas = pp.shared_areas(conn, "alpha", "beta", {"area:docs/standards": {"decision": "one_copy"}})
    assert [(a["area"], a["count"]) for a in areas] == [("docs/standards", 2), ("src/lib", 1)]
    assert areas[0]["decision"] == {"decision": "one_copy"}


def test_list_pairs_counts_overlaps_and_finds_shared_history(tmp_path: Path, copied: dict) -> None:
    conn = _index(tmp_path, {"new": copied["new"], "old": copied["old"], "alpha": tmp_path / "alpha",
                             "beta": tmp_path / "beta"})
    _finding(conn, "exact_file:1", "exact_file", 1.0, ("alpha", "a.md"), ("beta", "a.md"))
    _finding(conn, "exact_file:2", "exact_file", 1.0, ("alpha", "b.md"), ("beta", "b.md"), ("new", "b.md"))
    store = _store(tmp_path)
    store.set_decision("alpha", "beta", "area:docs", "keep_both")

    pairs = {(p["a"], p["b"]): p for p in pp.list_pairs(conn, store)["pairs"]}
    assert pairs[("alpha", "beta")]["overlaps"] == 2 and pairs[("alpha", "beta")]["decided"] == 1
    assert pairs[("alpha", "new")]["overlaps"] == 1
    assert pairs[("new", "old")]["detected"] == "copied" and pairs[("new", "old")]["overlaps"] == 0


def test_the_same_github_address_means_one_project(tmp_path: Path) -> None:
    a = pp.Side("a", tmp_path, pp.Ref("1", "main"), {}, primary_remote="github.com/o/x")
    b = pp.Side("b", tmp_path, pp.Ref("2", "main"), {}, primary_remote="github.com/o/x", first_commits=frozenset({"z"}))
    assert pp.detect_relation(a, b) == "same_project"


def test_a_common_word_gets_no_mentions() -> None:
    docs = {f"docs/{i}.md": "We send email to the customer.\n" for i in range(12)}
    docs["docs/2026-01-01-room.md"] = "The engage room is planned.\n"
    assert pp.mentions(docs, "lib/email") == []
    assert [m["path"] for m in pp.mentions(docs, "engage")] == ["docs/2026-01-01-room.md"]


# -------------------------------------------- inside one project, plain folders (M2)


def test_findings_wholly_inside_one_project_are_listed_apart_from_the_pairs(tmp_path: Path) -> None:
    (tmp_path / "alpha").mkdir()
    (tmp_path / "beta").mkdir()
    conn = _index(tmp_path, {"alpha": tmp_path / "alpha", "beta": tmp_path / "beta"})
    _finding(conn, "exact_file:1", "exact_file", 1.0, ("alpha", "docs/a.md"), ("alpha", "old/a.md"))
    _finding(conn, "near_duplicate:2", "near_duplicate", 0.7, ("alpha", "docs/b.md"), ("alpha", "docs/c.md"))
    _finding(conn, "exact_file:3", "exact_file", 1.0, ("alpha", "x.md"), ("beta", "x.md"))
    store = _store(tmp_path)
    store.set_decision("alpha", "alpha", "area:docs", "one_copy")

    listed = pp.list_pairs(conn, store)
    assert [(p["a"], p["b"], p["overlaps"]) for p in listed["pairs"]] == [("alpha", "beta", 1)]
    assert listed["within"] == [{"project": "alpha", "overlaps": 2, "decided": 1,
                                 "methods": {"exact_file": 1, "near_duplicate": 1}}]

    detail = pp.pair_detail(conn, store, "alpha", "alpha")
    assert detail["relation"]["kind"] == "within" and detail["decided"] == 1 and detail["local"] == {}
    assert [(a["area"], a["count"]) for a in detail["shared"]] == [("docs", 2)]
    assert detail["shared"][0]["decision"]["decision"] == "one_copy"
    paths = {tuple(loc["path"] for loc in item["alpha"]) for item in detail["shared"][0]["items"]}
    assert paths == {("docs/a.md", "old/a.md"), ("docs/b.md", "docs/c.md")}


def test_a_pair_with_a_plain_folder_shows_what_they_share_without_reading_git(tmp_path: Path, copied: dict) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    conn = _index(tmp_path, {"new": copied["new"], "plain": plain})
    _finding(conn, "exact_file:1", "exact_file", 1.0, ("new", "docs/notes.md"), ("plain", "notes.md"))

    detail = pp.pair_detail(conn, _store(tmp_path), "new", "plain")
    assert detail["relation"]["kind"] == "separate" and detail["relation"]["plain"] == ["plain"]
    assert "plain folder" in detail["relation"]["why"] and detail["local"] == {}
    assert [(a["area"], a["count"]) for a in detail["shared"]] == [("docs", 1)]
