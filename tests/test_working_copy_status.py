"""Which copy is current and how copies differ (Chunk 11, slice 11b)."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from backend.services import working_copies as wc
from backend.services import working_copy_status as st
from test_working_copies import FILES, _git, _repo, _settled, _write

REMOTE = "https://github.com/owner/gamma"


@pytest.fixture
def family(tmp_path: Path) -> dict:
    """A repository; a clone one commit behind; a linked worktree on a feature branch; a non-git backup."""
    pc = tmp_path / "pc"
    main = _repo(pc / "gamma", FILES | {".gitignore": "build-cache/\n"}, REMOTE)
    clone = pc / "gamma-clone"
    # Without --no-hardlinks the clone's objects are hard links to gamma's. NTFS caches each link's times in its
    # folder listing and refreshes them only when the file is opened through that link, so reading the clone
    # would look like a write in the snapshot.
    _git("clone", "-q", "--no-hardlinks", str(main), str(clone))
    _git("-C", str(clone), "remote", "set-url", "origin", REMOTE)
    _write(main, {"src/module_0.py": "def step_0(value):\n    return 0\n"})
    _git("-C", str(main), "commit", "-q", "-am", "second")
    feature = pc / "gamma-feature"
    _git("-C", str(main), "worktree", "add", "-q", "-b", "feature", str(feature))
    _write(feature, {"feature.py": "print('new')\n"})
    _git("-C", str(feature), "add", "-A")
    _git("-C", str(feature), "commit", "-q", "-m", "feature")
    backup = pc / "Archive" / "gamma backup"
    shutil.copytree(main, backup, ignore=shutil.ignore_patterns(".git"))
    _write(backup, {"build-cache/new.bin": "output\n" * 50})  # gamma's rules ignore it; gamma has no such folder
    return {"root": wc.Root("pc", pc, "full"), "pc": pc, "main": main, "clone": clone}


def _indices(result: wc.CopyScan) -> tuple[int, int, int, int]:
    at = {folder.handle: index for index, folder in enumerate(result.folders)}
    return at["pc:gamma"], at["pc:gamma-clone"], at["pc:gamma-feature"], at["pc:Archive/gamma backup"]


def test_the_current_copy_and_how_the_others_differ(family: dict) -> None:
    result = wc.scan([family["root"]])
    assert len(result.groups) == 1 and len(result.groups[0].members) == 4
    status = st.assess(result)[0]
    main, clone, feature, backup = _indices(result)

    # The worktree shares gamma's repository, so gamma stands for both; the backup is as new as gamma, but a
    # git copy is preferred.
    assert status.pool == tuple(m for m in status.members if m != feature) and status.worktrees() == [feature]
    assert status.status == "stale copies" and status.current == main
    behind = status.pair(main, clone)  # gamma's branches hold its second commit and the feature commit
    assert behind.basis == "commits" and behind.side(main).commits == 2 and behind.work(clone) == 0
    same = status.pair(main, backup)
    assert same.basis == "files" and same.work(main) == same.work(backup) == 0  # build output is ignored
    assert status.pair(clone, backup).side(backup).newer == ("src/module_0.py",)
    assert status.states[feature].branch == "feature"
    assert status.states[feature].repository == status.states[main].repository != status.states[clone].repository
    assert status.states[clone].unpushed == 0 and status.states[main].unpushed is None
    assert status.summary(result.folders) == "Current: pc:gamma; 1 copy is behind it; plus 1 linked worktree"

    lines = st.describe(result.folders, status)
    assert lines[0] == "[stale copies] " + status.summary(result.folders)
    assert lines[1].startswith("  * pc:gamma  (git main, newest change ")
    assert lines[4].startswith("  ~ pc:gamma-feature  (git feature, linked worktree, newest change ")
    assert lines[5:] == ["    pc:gamma has 2 commits that pc:gamma-clone lacks"]


def test_work_in_a_behind_copy_makes_the_group_diverged_and_git_writes_nothing(family: dict) -> None:
    clone = family["clone"]
    _write(clone, {"notes.md": "work in progress\n", "README.md": "# Gamma\n\nchanged in the clone\n"})
    later = (clone / "src" / "module_2.py").stat().st_mtime + 60
    os.utime(clone / "src" / "module_2.py", (later, later))  # same contents, new time: plain git status would
    before = _settled(family["pc"])  # refresh the index and rewrite it

    result = wc.scan([family["root"]])
    status = st.assess(result)[0]

    assert wc.snapshot_changes(before, wc.metadata_snapshot(family["pc"])) == 0
    main, clone_i, feature, backup = _indices(result)
    assert status.status == "diverged" and status.current is None
    assert status.states[clone_i].changes == ("README.md", "notes.md")  # the touched file is unchanged
    assert status.pair(main, clone_i).side(clone_i).uncommitted == 2
    assert set(status.holders()) == {main, clone_i, backup}  # the backup's module_0 is newer than the clone's
    assert status.worktrees() == [feature]
    assert status.summary(result.folders) == ("Diverged: no copy has all the work; 3 copies have work another lacks; "
                                              "plus 1 linked worktree")
    assert any(line.startswith("    pc:gamma-clone has 2 uncommitted changes that pc:gamma lacks")
               for line in st.describe(result.folders, status))


def test_a_commit_the_other_copy_has_fetched_is_not_work_it_lacks(family: dict) -> None:
    clone = family["clone"]
    _write(clone, {"notes.md": "committed in the clone\n"})
    _git("-C", str(clone), "add", "-A")
    _git("-C", str(clone), "commit", "-q", "-m", "clone work")
    result = wc.scan([family["root"]])
    main, clone_i, _, _ = _indices(result)
    status = st.assess(result)[0]
    assert status.pair(main, clone_i).side(clone_i).commits == 1 and status.status == "diverged"

    _git("-C", str(family["main"]), "fetch", "-q", str(clone), "main:refs/remotes/clone/main")
    result = wc.scan([family["root"]])
    main, clone_i, _, _ = _indices(result)
    status = st.assess(result)[0]
    assert status.pair(main, clone_i).side(clone_i).commits == 0  # gamma holds it on a remote-tracking branch
    assert status.status == "stale copies" and status.current == main


def test_status_paths_skip_renamed_originals_and_secret_names() -> None:
    text = "R  new.py\0old.py\0 M src/app.py\0?? .env.local\0?? notes/todo.md\0"
    assert st.parse_status(text) == ("new.py", "notes/todo.md", "src/app.py")
