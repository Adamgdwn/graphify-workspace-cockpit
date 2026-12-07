"""The light check: a folder's copies from the stored scan, with live git state (owner decision 2026-12-07)."""

from __future__ import annotations

import io
import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from backend import lookup
from backend.services import light_check as lc
from backend.services import working_copies as wc
from backend.services.working_copy_status import STATUS_SCHEMA

NOW = datetime(2026, 12, 7, 15, 0, tzinfo=timezone.utc)


def _inventory(path: Path, groups: list[dict], scanned_at: datetime = NOW - timedelta(hours=2)) -> Path:
    conn = sqlite3.connect(path)
    conn.executescript("CREATE TABLE scan_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);" + STATUS_SCHEMA)
    conn.execute("INSERT INTO scan_meta VALUES ('scanned_at', ?)", (scanned_at.isoformat(),))
    for number, group in enumerate(groups):
        conn.execute("INSERT INTO copy_status VALUES (?, ?, ?, ?, ?)",
                     (f"fp{number}", group["status"], group.get("current"), group["summary"], json.dumps(group)))
    conn.commit()
    conn.close()
    return path


def _group(*handles: str, current: str | None = None, status: str = "stale copies") -> dict:
    return {"status": status, "current": current, "summary": f"Current: {current}",
            "copies": [{"handle": handle} for handle in handles], "pairs": []}


def _roots(tmp_path: Path) -> list[wc.Root]:
    return [wc.Root("profile", tmp_path / "home", "full"),
            wc.Root("code", tmp_path / "home" / "Code", "full"),
            wc.Root("org", tmp_path / "org", "metadata")]


def test_locate_prefers_the_most_specific_root(tmp_path: Path) -> None:
    roots = _roots(tmp_path)
    place = lc.locate(roots, tmp_path / "home" / "Code" / "app" / "src")
    assert place is not None and (place.root.label, place.rel) == ("code", "app/src")
    assert lc.locate(roots, tmp_path / "home").rel == ""
    assert lc.locate(roots, tmp_path / "elsewhere") is None


def test_a_session_inside_a_project_finds_the_project_group(tmp_path: Path) -> None:
    inventory = _inventory(tmp_path / "inv.sqlite3", [
        _group("code:app", "profile:Backup/app", current="code:app"),
        _group("code:other", "profile:Old/other"),
    ])
    group = lc.find_group(inventory, lc.Place(_roots(tmp_path)[1], "app/src/deep"))
    assert group is not None and group.handle == "code:app"
    assert lc.find_group(inventory, lc.Place(_roots(tmp_path)[1], "application")) is None


def test_a_copy_at_a_root_does_not_claim_every_folder_under_it(tmp_path: Path) -> None:
    inventory = _inventory(tmp_path / "inv.sqlite3", [_group("code:", "profile:Backup/Code")])
    assert lc.find_group(inventory, lc.Place(_roots(tmp_path)[1], "unrelated")) is None


def test_check_reads_live_git_only_in_full_roots(tmp_path: Path) -> None:
    for folder in (tmp_path / "home" / "Code" / "app", tmp_path / "home" / "Backup" / "app"):
        (folder / ".git").mkdir(parents=True)
    inventory = _inventory(tmp_path / "inv.sqlite3", [
        _group("code:app", "profile:Backup/app", "org:Shared/app", current="profile:Backup/app", status="diverged"),
    ])
    calls: list[Path] = []

    def git(folder: Path, args, stdin=None) -> str | None:
        calls.append(folder)
        if args[0] == "symbolic-ref":
            return "main\n"
        if args[0] == "status":
            return " M a.py\0?? b.py\0" if folder.name == "app" and folder.parent.name == "Code" else ""
        return "2\n" if folder.parent.name == "Code" else "0\n"

    lines = lc.check(_roots(tmp_path), inventory, tmp_path / "home" / "Code" / "app", NOW, git)
    assert lines[0] == "Light check: this folder has 2 other copies (diverged; scan 2 h old)."
    assert "  - code:app [this folder]: branch main, 2 unpushed, 2 uncommitted" in lines
    assert "  - profile:Backup/app [current]: branch main, pushed, clean" in lines
    assert "  - org:Shared/app: metadata root, not opened" in lines
    assert all(tmp_path / "org" not in call.parents for call in calls)


def test_no_copies_and_outside_roots_print_nothing(tmp_path: Path) -> None:
    inventory = _inventory(tmp_path / "inv.sqlite3", [_group("code:app", "profile:Backup/app")])
    assert lc.check(_roots(tmp_path), inventory, tmp_path / "home" / "Code" / "solo", NOW) == []
    assert lc.check(_roots(tmp_path), inventory, tmp_path / "nowhere", NOW) == []
    assert lc.check(_roots(tmp_path), tmp_path / "missing.sqlite3", tmp_path / "home" / "Code" / "app", NOW) == []


def test_refresh_is_due_when_the_scan_is_missing_or_old(tmp_path: Path) -> None:
    assert lc.needs_refresh(tmp_path / "missing.sqlite3", NOW, timedelta(hours=24))
    fresh = _inventory(tmp_path / "fresh.sqlite3", [], NOW - timedelta(hours=3))
    old = _inventory(tmp_path / "old.sqlite3", [], NOW - timedelta(days=2))
    assert not lc.needs_refresh(fresh, NOW, timedelta(hours=24))
    assert lc.needs_refresh(old, NOW, timedelta(hours=24))


def test_the_session_hook_never_fails(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"cwd": str(tmp_path)})))
    # No roots file beside this index: the check reports to stderr and the session still starts.
    assert lookup.main(["--index", str(tmp_path / "lookup-index.sqlite3"), "copies", "check", "--hook"]) == 0
    assert capsys.readouterr().out == ""


def test_the_session_hook_reads_the_folder_from_stdin(tmp_path: Path, monkeypatch, capsys) -> None:
    home = tmp_path / "home"
    (home / "app").mkdir(parents=True)
    index_file = tmp_path / "state" / "lookup-index.sqlite3"
    index_file.parent.mkdir()
    (index_file.parent / "working-copy-roots.json").write_text(
        json.dumps({"roots": [{"label": "profile", "path": str(home), "mode": "full"}]}), encoding="utf-8")
    _inventory(wc.inventory_path(index_file), [_group("profile:app", "profile:copy/app")])
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"cwd": str(home / "app")})))
    assert lookup.main(["--index", str(index_file), "copies", "check", "--hook"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("Light check: this folder has 1 other copy (stale copies;")
    assert "profile:app [this folder]: not a git folder" in out
