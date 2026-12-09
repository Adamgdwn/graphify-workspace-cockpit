"""Similar items in the folders not chosen (plan slice M4): the light check, its kept answer and its surfaces."""

from __future__ import annotations

import json
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import main
from backend.services import elsewhere as ew
from backend.services import working_copies as wc
from backend.workspace_scope import DEFAULT_EXCLUDE_PATTERNS

PARA = ("The pricing model charges a flat monthly fee per site, with a setup fee that covers the first "
        "inspection, the asset register and two training sessions for the site team, billed on signature "
        "and renewed each year.")
OTHER_PARA = ("Each inspection report lists the faults found, the parts replaced and the next visit, and it is "
              "sent to the site manager within two working days of the visit, with photographs of each fault "
              "attached for the record.")
COPY = "identical bytes " * 40
PLAN = f"# Pricing plan\n\n## Monthly fee per site\n\n{PARA}\n\n## Setup fee and training\n\nShort.\n"


def _write(root: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")


def _profile(root: Path, *chosen: Path) -> dict:
    return {"root": str(root), "profile_name": "Test", "included_paths": [str(c) for c in chosen],
            "excluded_paths": [], "exclude_patterns": list(DEFAULT_EXCLUDE_PATTERNS), "signal": {}}


@pytest.fixture
def scope(tmp_path: Path) -> tuple[Path, Path]:
    root = tmp_path / "projects"
    chosen = root / "apps" / "service-desk"
    _write(chosen, {
        "docs/pricing-plan.md": PLAN,
        "docs/visit-reports.md": f"# Visit reports\n\n{OTHER_PARA}\n",
        "data/copy.txt": COPY,
        "src/main.py": "print('hello')\n" * 20,
        "src/asset_register.py": "def register():\n    return 1\n",
    })
    _write(root / "apps" / "field-app", {"notes/old-pricing.md": f"Older notes.\n\n{PARA}\n"})
    _write(root / "archive", {
        "copy-renamed.txt": COPY,  # identical file under another name
        "headings.md": "# Notes\n\n## Monthly fee per site\n\nOther words.\n\n## Setup fee and training\n\nMore.\n",
        "one-heading.md": "## Monthly fee per site\n\nNothing else in common.\n",  # one heading: not enough
        "asset_register.py": "class Different:\n    pass\n",  # distinctive name, different content
        "main.py": "print('other')\n",  # generic name: never a match
        "node_modules/pkg/copy.txt": COPY,  # an ignored folder is never entered
        ".env.local": COPY,  # a likely secret is never listed
    })
    for number in range(ew.COMMON_FOLDERS + 1):  # the visit-report paragraph is in many folders: common
        _write(root / f"common-{number}", {"report.md": f"# Report {number}\n\n{OTHER_PARA}\n"})
    return root, chosen


def test_folders_not_chosen_open_the_folder_that_holds_a_chosen_one(scope) -> None:
    root, chosen = scope
    rules = ew.Rules.from_profile(_profile(root, chosen))
    names = {p.relative_to(root).as_posix() for p in ew.folders_not_chosen(root, [chosen], rules)}
    assert "apps/field-app" in names and "archive" in names
    assert "apps" not in names and "apps/service-desk" not in names


def test_each_signal_finds_its_match_and_common_or_weak_ones_are_left_out(scope) -> None:
    root, chosen = scope
    result = ew.check(_profile(root, chosen))
    folders = {f["folder"]: f for f in result["folders"]}
    assert result["chosen"] == ["apps/service-desk"]
    archive = {m["there"]: m for m in folders["archive"]["matches"]}
    assert archive["copy-renamed.txt"]["how"] == ["same_file"]
    assert archive["copy-renamed.txt"]["here"] == "apps/service-desk/data/copy.txt"
    assert archive["headings.md"]["how"] == ["same_heading"]
    assert archive["headings.md"]["detail"].startswith("2 headings in common")
    assert archive["asset_register.py"]["how"] == ["same_name"]
    assert set(archive) == {"copy-renamed.txt", "headings.md", "asset_register.py"}  # one heading, main.py: no
    field = folders["apps/field-app"]["matches"]
    assert [(m["there"], m["how"], m["detail"]) for m in field] == [
        ("notes/old-pricing.md", ["same_text"], "1 paragraph in common")]
    assert not any(name.startswith("common-") for name in folders)  # in more folders than COMMON_FOLDERS
    assert result["common"] == ew.COMMON_FOLDERS + 2  # the six common reports, and one-heading.md
    assert folders["archive"]["counts"] == {"same_file": 1, "same_heading": 1, "same_name": 1}
    assert result["items"] == 4


def test_a_git_project_elsewhere_is_listed_by_git(scope) -> None:
    root, chosen = scope
    repo = root / "tooling"
    _write(repo, {"kept/copy.txt": COPY, "ignored/copy.txt": COPY, ".gitignore": "ignored/\n"})
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    result = ew.check(_profile(root, chosen))
    tooling = next(f for f in result["folders"] if f["folder"] == "tooling")
    assert [m["there"] for m in tooling["matches"]] == ["kept/copy.txt"]  # new, not ignored: listed


def test_cloud_only_files_are_skipped_from_the_listing_without_being_opened(scope, monkeypatch) -> None:
    root, chosen = scope
    _write(root / "synced", {"cloud.txt": COPY})
    cloud = root / "synced" / "cloud.txt"
    real_attrs, real_hash, real_read = wc.stat_attrs, ew.file_hash, ew._read
    cloud_size = len(COPY) + 1  # a unique size marks only this file as a cloud-only placeholder
    cloud.write_text(COPY + "x", encoding="utf-8")
    opened: list[str] = []
    monkeypatch.setattr(wc, "stat_attrs", lambda st: real_attrs(st) | (wc._OFFLINE if st.st_size == cloud_size else 0))
    monkeypatch.setattr(ew, "file_hash", lambda p: opened.append(str(p)) or real_hash(p))
    monkeypatch.setattr(ew, "_read", lambda p: opened.append(str(p)) or real_read(p))
    result = ew.check(_profile(root, chosen))
    assert "synced" not in {f["folder"] for f in result["folders"]}
    assert str(cloud) not in opened


def test_a_folder_listing_stops_at_its_limit_and_says_so(scope, monkeypatch) -> None:
    root, chosen = scope
    monkeypatch.setattr(ew, "MAX_FILES_PER_FOLDER", 2)
    result = ew.check(_profile(root, chosen))
    assert "archive" in result["stopped"]
    assert "listing stopped after 2 files in: " in "\n".join(ew.lines(result))


def test_nothing_is_written_into_the_folders(scope, tmp_path: Path) -> None:
    root, chosen = scope
    before = sorted((p.as_posix(), p.stat().st_mtime_ns) for p in root.rglob("*"))
    ew.saved_check(_profile(root, chosen), tmp_path / "state" / "elsewhere.json",
                   lambda path, data: (path.parent.mkdir(parents=True, exist_ok=True), path.write_text(json.dumps(data))))
    assert sorted((p.as_posix(), p.stat().st_mtime_ns) for p in root.rglob("*")) == before


def test_the_answer_is_kept_for_an_hour_and_checked_again_on_change(tmp_path: Path) -> None:
    cache = tmp_path / "elsewhere.json"
    runs: list[dict] = []
    clock = [datetime(2026, 12, 9, 12, tzinfo=timezone.utc)]

    def compute(profile):
        runs.append(profile)
        return {"items": len(runs)}

    def write(path, data):
        path.write_text(json.dumps(data), encoding="utf-8")

    def ask(profile, **kw):
        return ew.saved_check(profile, cache, write, now=lambda: clock[0], compute=compute, **kw)

    first = ask({"root": "a"})
    assert first["items"] == 1 and first["checked_at"] == "2026-12-09T12:00:00+00:00"
    clock[0] += timedelta(minutes=59)
    assert ask({"root": "a"})["items"] == 1  # kept
    assert ask({"root": "a"}, refresh=True)["items"] == 2
    assert ask({"root": "b"})["items"] == 3  # other folders
    clock[0] += timedelta(hours=1)
    assert ask({"root": "b"})["items"] == 4  # too old


def test_the_map_and_agents_get_the_same_answer(scope, monkeypatch, tmp_path: Path, capsys) -> None:
    from backend import lookup

    root, chosen = scope
    scope_file = tmp_path / "workspace-scope.json"
    scope_file.write_text(json.dumps(_profile(root, chosen)), encoding="utf-8")
    cache = tmp_path / "state" / "elsewhere-check.json"
    monkeypatch.setattr(main, "WORKSPACE_SCOPE_FILE", scope_file)
    monkeypatch.setattr(main, "ELSEWHERE_CHECK_FILE", cache)
    monkeypatch.setattr(main, "API_KEY", "")
    response = TestClient(main.app).get("/map/elsewhere")
    assert response.status_code == 200, response.text
    answer = response.json()
    assert answer["items"] == 4 and answer["checked_at"]

    monkeypatch.setattr(lookup, "WORKSPACE_SCOPE_FILE", scope_file)
    monkeypatch.setattr(lookup, "ELSEWHERE_CHECK_FILE", cache)
    assert lookup.main(["elsewhere"]) == 0
    text = capsys.readouterr().out
    assert text.startswith("4 similar items in 2 of the ")
    assert "archive/copy-renamed.txt  ~  apps/service-desk/data/copy.txt  identical file" in text
    assert f"checked {answer['checked_at']}" in text  # the kept answer, not a new check


def test_the_map_says_when_no_folders_are_saved(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(main, "WORKSPACE_SCOPE_FILE", tmp_path / "missing.json")
    monkeypatch.setattr(main, "API_KEY", "")
    response = TestClient(main.app).get("/map/elsewhere")
    assert response.status_code == 404
    assert "Choose them on Scope" in response.json()["detail"]


def test_heading_and_name_rules() -> None:
    assert ew.heading_key("2. Monthly fee — per site!") == "monthly fee per site"
    assert ew.heading_key("Overview") is None
    assert ew.headings("```\n# not a heading here\n```\n# A real heading here\n") == {
        "a real heading here": "A real heading here"}
    assert ew.distinctive_name("pricing-plan.md") and ew.distinctive_name("MapSpace.tsx")
    assert not ew.distinctive_name("build.mjs") and not ew.distinctive_name("README.md")
    assert not ew.distinctive_name("vite.config.ts")
