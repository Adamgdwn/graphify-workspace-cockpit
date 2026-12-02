"""Who made the changes a copy holds (Chunk 11, slice 11c)."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

from backend.services import working_copies as wc
from backend.services import working_copy_authors as wa
from backend.services import working_copy_status as st
from test_working_copies import FILES, _git, _repo, _write

REMOTE = "https://github.com/owner/delta"
BASE = int(time.time()) - 86_400  # file times one day ago, in seconds
SECRET = "PRIVATE SESSION TEXT"


def _iso(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, tz=timezone.utc).isoformat().replace("+00:00", "Z")


def _at(path: Path, seconds: int) -> Path:
    os.utime(path, (seconds, seconds))
    return path


def _lines(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(record) + "\n" for record in records), encoding="utf-8")


def _claude_edit(seconds: int, target: Path, tool: str = "Write") -> dict:
    return {"type": "assistant", "timestamp": _iso(seconds), "sessionId": "session-one",
            "message": {"model": "claude-test-model", "content": [
                {"type": "text", "text": SECRET},
                {"type": "tool_use", "id": "t1", "name": tool, "input": {"file_path": str(target), "content": SECRET}}]}}


@pytest.fixture
def scene(tmp_path: Path) -> dict:
    """Two diverged clones and a non-git backup; edits recorded in a Claude Code log and a Codex log."""
    pc = tmp_path / "pc"
    main = _repo(pc / "delta", FILES, REMOTE)
    clone = pc / "delta-clone"
    _git("clone", "-q", "--no-hardlinks", str(main), str(clone))
    _git("-C", str(clone), "remote", "set-url", "origin", REMOTE)
    _write(clone, {"notes.md": "clone work\n"})
    _git("-C", str(clone), "add", "-A")
    _git("-C", str(clone), "commit", "-q", "-m", "clone work\n\nCo-authored-by: Helper Bot <bot@example.com>")
    _write(main, {"src/module_0.py": "def step_0(value):\n    return 0\n"})
    _git("-C", str(main), "commit", "-q", "-am", "second")
    backup = pc / "Old" / "delta backup"
    shutil.copytree(main, backup, ignore=shutil.ignore_patterns(".git"))

    files = {name: _at(_write(clone, {name: f"{name}\n"}) / name, BASE + offset)
             for name, offset in (("agent.py", 0), ("patched.py", 100), ("manual.py", 200), ("stale.py", 300))}
    draft = _at(_write(backup, {"draft.md": "draft\n"}) / "draft.md", BASE + 400)

    logs = tmp_path / "logs"
    _lines(logs / "claude" / "project" / "session-one.jsonl", [
        {"type": "user", "timestamp": _iso(BASE - 10), "message": {"content": SECRET}},
        _claude_edit(BASE - 5, files["agent.py"]),  # written five seconds before the file's time
        _claude_edit(BASE + 300 - 7200, files["stale.py"], "Edit"),  # two hours before: too old to match
        _claude_edit(BASE + 400 - 120, draft),  # after a two-minute permission wait
    ])
    _lines(logs / "codex" / "2026" / "12" / "02" / "rollout-1.jsonl", [
        {"timestamp": _iso(BASE), "type": "session_meta", "payload": {"id": "codex-session", "cwd": str(clone),
                                                                      "base_instructions": {"text": SECRET}}},
        {"timestamp": _iso(BASE), "type": "turn_context", "payload": {"cwd": str(clone), "model": "codex-test-model"}},
        {"timestamp": _iso(BASE + 101), "type": "event_msg", "payload": {
            "type": "patch_apply_end", "success": True, "changes": {"patched.py": {"type": "add", "content": SECRET}}}},
        {"timestamp": _iso(BASE + 200), "type": "event_msg", "payload": {
            "type": "patch_apply_end", "success": False, "changes": {"manual.py": {"type": "add", "content": "x"}}}},
    ])
    sources = (wa.LogSource("Claude Code", "claude", logs / "claude"), wa.LogSource("Codex", "codex", logs / "codex"))
    return {"root": wc.Root("pc", pc, "full"), "sources": sources, "logs": logs, "db": tmp_path / "inventory.sqlite3"}


def _run(scene: dict):
    result = wc.scan([scene["root"]])
    statuses = st.assess(result)
    conn = sqlite3.connect(scene["db"], isolation_level=None)
    counts = wa.refresh_edits(conn, scene["sources"])
    edits = wa.EditIndex.load(conn, wa.wanted_paths(result.folders, statuses))
    found = wa.attribute(result, statuses, edits)
    wa.write_authors(conn, result, found)
    at = {folder.handle: index for index, folder in enumerate(result.folders)}
    return result, statuses, found, counts, conn, at


def test_each_change_is_labelled_by_its_record(scene: dict) -> None:
    result, statuses, found, counts, conn, at = _run(scene)
    assert len(statuses) == 1 and statuses[0].status == "diverged"
    authors = found[0]
    main, clone, backup = at["pc:delta"], at["pc:delta-clone"], at["pc:Old/delta backup"]

    assert [(r.author, r.coauthors) for r in authors[clone].commits] == [("Test", ("Helper Bot",))]
    assert [(r.author, r.coauthors) for r in authors[main].commits] == [("Test", ())]
    changes = {c.path: (c.source, c.edit and (c.edit.agent, c.edit.model, c.edit.session)) for c in authors[clone].changes}
    assert changes == {
        "agent.py": ("agent session log", ("Claude Code", "claude-test-model", "session-one")),
        "patched.py": ("agent session log", ("Codex", "codex-test-model", "codex-session")),
        "manual.py": ("no record", None),  # the only patch for it failed
        "stale.py": ("no record", None),  # the only edit was two hours earlier
    }
    assert {c.path: c.source for c in authors[backup].changes} == {
        "draft.md": "agent session log", "src/module_0.py": "no record"}  # module_0 is newer than the clone's

    assert wa.who_text(wa.as_dict(authors[clone])) ==("1 commit (commit record: Test with Helper Bot 1); 4 changed files "
                                           "(no record 2, agent session log: Claude Code, claude-test-model 1, "
                                           "agent session log: Codex, codex-test-model 1)")
    assert counts.logs == 2 and counts.read == 2 and counts.edits == 4

    # Only paths, times, agents, sessions and models are stored: no session text, file contents or e-mail.
    stored = "\n".join(str(row) for table in ("agent_logs", "agent_edits", "copy_authors")
                       for row in conn.execute(f"SELECT * FROM {table}"))
    conn.close()
    assert SECRET not in stored and "bot@example.com" not in stored and "Helper Bot" in stored


def test_session_logs_are_read_again_only_when_they_change(scene: dict) -> None:
    *_, counts, conn, _ = _run(scene)
    conn.close()
    *_, counts, conn, _ = _run(scene)
    assert counts.read == 0 and counts.edits == 4
    conn.close()
    log = next((scene["logs"] / "claude").glob("**/*.jsonl"))
    with log.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(_claude_edit(BASE, log.parent / "other.py")) + "\n")
    *_, counts, conn, _ = _run(scene)
    assert counts.read == 1 and counts.edits == 5
    shutil.rmtree(scene["logs"] / "codex")
    *_, counts, conn, _ = _run(scene)
    conn.close()
    assert counts.logs == 1 and counts.edits == 4  # a log that is gone is forgotten (its one patch)


def test_log_sources_come_from_the_roots_file(tmp_path: Path) -> None:
    path = tmp_path / "working-copy-roots.json"
    path.write_text(json.dumps({"roots": []}))
    assert [s.format for s in wa.load_sources(path, home=tmp_path)] == ["claude", "codex"]
    path.write_text(json.dumps({"roots": [], "agent_logs": []}))
    assert wa.load_sources(path) == ()
    for bad, message in (({"agent": "X", "format": "other", "path": str(tmp_path)}, "format"),
                         ({"agent": "X", "format": "codex", "path": "relative"}, "absolute")):
        path.write_text(json.dumps({"roots": [], "agent_logs": [bad]}))
        with pytest.raises(ValueError, match=message):
            wa.load_sources(path)
