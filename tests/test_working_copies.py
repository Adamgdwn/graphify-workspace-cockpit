"""The copy scan (Chunk 11a): project discovery, copy grouping, and the read-only rules for metadata roots."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend import lookup
from backend.services import findings as fs
from backend.services import lookup_index as index
from backend.services import lookup_query as lq
from backend.services import working_copies as wc
from backend.services import working_copy_status as st
from lookup_fixtures import build_index

FILES = {f"src/module_{i}.py": f"def step_{i}(value):\n    return value * {i} + {i * 7}\n" * (i + 2) for i in range(8)}
FILES |= {"README.md": "# Alpha\n\nAlpha keeps the ledger in order.\n" * 3, "package.json": '{"name": "alpha"}\n'}
TEMPLATE = {f"docs/standards/rule_{i}.md": f"# Rule {i}\n\nEvery change names its owner and its check {i}.\n"
            for i in range(6)}
REMOTE = "https://someone:token123@github.com/owner/alpha.git"


def _git(*args: str) -> None:
    subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", *args],
                   check=True, capture_output=True)


def _write(root: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    return root


def _repo(root: Path, files: dict[str, str], remote: str) -> Path:
    _write(root, files)
    _git("init", "-q", "-b", "main", str(root))  # named, so the tests do not depend on git's default branch
    _git("-C", str(root), "remote", "add", "origin", remote)
    _git("-C", str(root), "add", "-A")
    _git("-C", str(root), "commit", "-q", "-m", "first")
    return root


def _offline(path: Path) -> bool:
    """Mark a file offline, as Windows marks some cloud files. False where that cannot be done."""
    if sys.platform != "win32":
        return False
    import ctypes

    return bool(ctypes.windll.kernel32.SetFileAttributesW(str(path), wc._OFFLINE | 0x20))


def _settled(root: Path) -> wc.Snapshot:
    """A snapshot once the tree stops changing: NTFS updates a new folder's times in its parent a moment later."""
    snap = wc.metadata_snapshot(root)
    for _ in range(40):
        time.sleep(0.05)
        again = wc.metadata_snapshot(root)
        if again == snap:
            return snap
        snap = again
    raise AssertionError("the planted tree did not settle")


@pytest.fixture
def planted(tmp_path: Path) -> dict:
    """A full root with a repository, its clone, a renamed non-git copy and unrelated projects, and a metadata root."""
    profile, org = tmp_path / "profile", tmp_path / "org"
    alpha = _repo(profile / "Code" / "alpha", FILES | TEMPLATE | {".env": "API_TOKEN=" + "x" * 50,
                                                                 ".gitignore": "build-cache/\n"}, REMOTE)
    _write(alpha, {"build-cache/out.bin": "ignored by git\n" * 10})
    clone = profile / "Code" / "alpha-clone"
    _git("clone", "-q", str(alpha), str(clone))
    _git("-C", str(clone), "remote", "set-url", "origin", "git@github.com:owner/alpha.git")
    fork = profile / "Code" / "alpha-fork"  # its own origin; alpha is only its upstream
    _git("clone", "-q", str(alpha), str(fork))
    _git("-C", str(fork), "remote", "set-url", "origin", "https://github.com/someone-else/alpha-fork")
    _git("-C", str(fork), "remote", "add", "upstream", REMOTE)
    backup = _write(profile / "Old stuff" / "Ledger backup 2026", FILES | {"src/module_1.py": "changed\n",
                                                                          "notes/extra.md": "new work\n"})
    _repo(profile / "Code" / "beta", TEMPLATE | {"package.json": '{"name": "beta"}\n', "app.py": "print(1)\n"},
          "https://github.com/owner/beta")
    _write(profile / "Tools" / "web", {"package.json": "{}", "sub/package.json": "{}", "index.js": "1"})
    _write(profile / ".hidden-tools" / "x", {"package.json": "{}"})
    _write(profile / "Container", {"package.json": "{}", "START_HERE.md": "notes"})
    _write(profile / "Notes", {"START_HERE.md": "notes", "a.md": "x"})  # a notes file alone is not a project
    _repo(profile / "Container" / "inner", {"go.mod": "module inner\n"}, "https://github.com/owner/inner")

    copy = _write(org / "Projects" / "Alpha (copy)", FILES | {".git/config": "[core]\n", ".env": "SECRET=1\n"})
    cloud = copy / "README.md"
    roots = [wc.Root("profile", profile, "full"), wc.Root("org", org, "metadata")]
    cloud = cloud if _offline(cloud) else None
    _settled(org)
    return {"roots": roots, "org": org, "copy": copy, "cloud": cloud, "alpha": alpha}


def _spies(monkeypatch=None):
    git_calls: list[Path] = []
    hashed: list[Path] = []

    def git(folder: Path, args, stdin=None):
        git_calls.append(folder)
        return wc.run_git(folder, args, stdin)

    def hasher(path: Path):
        hashed.append(path)
        return wc.hash_file(path)

    return git, hasher, git_calls, hashed


def _handles(result: wc.CopyScan, group: wc.CopyGroup) -> set[str]:
    return {result.folders[i].handle for i in group.members}


def test_planted_copies_are_grouped_and_the_metadata_root_is_only_listed(planted: dict) -> None:
    git, hasher, git_calls, hashed = _spies()
    before = _settled(planted["org"])

    result = wc.scan(planted["roots"], git=git, hasher=hasher)

    found = {folder.handle: folder.kind for folder in result.folders}
    assert found == {
        "profile:Code/alpha": "git", "profile:Code/alpha-clone": "git", "profile:Code/alpha-fork": "git",
        "profile:Code/beta": "git",
        "profile:Container/inner": "git", "profile:Old stuff/Ledger backup 2026": "project",
        "profile:Tools/web": "project", "org:Projects/Alpha (copy)": "git",
    }  # the container, the nested package and the hidden folder are not projects
    assert [_handles(result, group) for group in result.groups] == [{
        "profile:Code/alpha", "profile:Code/alpha-clone", "profile:Old stuff/Ledger backup 2026",
        "org:Projects/Alpha (copy)",
    }]  # beta shares template files with alpha, and the fork shares every file and a remote, but each has its own
    # origin, so neither is a copy
    alpha = next(f for f in result.folders if f.handle == "profile:Code/alpha")
    assert alpha.identity.remotes == {"github.com/owner/alpha"}  # the token in the URL is dropped
    fork = next(f for f in result.folders if f.handle == "profile:Code/alpha-fork")
    assert fork.identity.primary == "github.com/someone-else/alpha-fork" and len(fork.identity.remotes) == 2
    assert "build-cache/out.bin" not in alpha.files and ".env" not in alpha.files  # ignored by git; secret name

    # Slice 11b: the comparison runs under the same spies.
    status = st.assess(result, git=git, hasher=hasher)[0]
    at = {folder.handle: index for index, folder in enumerate(result.folders)}
    alpha_i, backup_i, org_i = at["profile:Code/alpha"], at["profile:Old stuff/Ledger backup 2026"], at[
        "org:Projects/Alpha (copy)"]
    assert status.status == "diverged"  # the backup has new work, and alpha has files the backup lacks
    backup_side = status.pair(alpha_i, backup_i).side(backup_i)
    assert backup_side.only == ("notes/extra.md",) and backup_side.newer == ("src/module_1.py",)
    org_pair = status.pair(alpha_i, org_i)
    assert org_pair.unconfirmed == len(FILES) and org_pair.work(org_i) == 0  # same sizes; nothing opened to check

    # Read-only rules: no git command and no file opened in the metadata root, no secret or cloud file hashed.
    org = str(planted["org"])
    assert git_calls and not any(str(folder).startswith(org) for folder in git_calls)
    assert not any(str(path).startswith(org) for path in hashed)
    assert not any(path.name == ".env" for path in hashed)
    after = wc.metadata_snapshot(planted["org"])
    assert wc.snapshot_changes(before, after) == 0
    if planted["cloud"] is not None:
        assert wc.cloud_only_count(before) == wc.cloud_only_count(after) == 1
        copy = next(f for f in result.folders if f.root.label == "org")
        assert copy.files["README.md"].cloud_only

    finding = result.findings()[0]
    assert finding.method == "folder_copy" and finding.kind == "overlap"
    assert {loc.repo for loc in finding.locations} == {"profile", "org"}
    assert "git remote" in finding.detail and "files" in finding.detail and "names and sizes only" in finding.detail
    assert finding.fingerprint == wc.scan(planted["roots"]).findings()[0].fingerprint  # stable across scans


def test_full_root_contents_must_agree(tmp_path: Path) -> None:
    """Same names and sizes but different contents in two full-root folders is not a copy."""
    files = {f"part_{i}.txt": "a" * (100 + i) for i in range(8)} | {"package.json": "{}"}
    _write(tmp_path / "one", files)
    _write(tmp_path / "two", {path: text.replace("a", "b") for path, text in files.items()})
    assert wc.scan([wc.Root("local", tmp_path, "full")]).groups == ()

    shutil.rmtree(tmp_path / "two")
    _write(tmp_path / "two", files)
    result = wc.scan([wc.Root("local", tmp_path, "full")])
    assert "contents confirmed 9/9" in result.findings()[0].detail


def test_a_full_root_does_not_enter_other_roots_or_excluded_folders(tmp_path: Path) -> None:
    _write(tmp_path / "Business" / "app", {"package.json": "{}"})
    _write(tmp_path / "Skip me" / "app", {"package.json": "{}"})
    _write(tmp_path / "Code" / "app", {"package.json": "{}"})
    roots = [wc.Root("profile", tmp_path, "full", frozenset({"skip me"})),
             wc.Root("biz", tmp_path / "Business", "metadata")]
    assert [f.handle for f in wc.scan(roots).folders] == ["profile:Code/app", "biz:app"]


def test_a_full_root_skips_network_mounts_and_mac_file_provider_folders(tmp_path: Path, monkeypatch) -> None:
    """Chunk 13a: on Linux OneDrive is a FUSE mount, on Mac it lives under Library/CloudStorage."""
    _write(tmp_path / "Code" / "app", {"package.json": "{}"})
    _write(tmp_path / "OneDrive Org" / "proj", {"package.json": "{}"})
    _write(tmp_path / "Library" / "CloudStorage" / "OneDrive-Org" / "proj", {"package.json": "{}"})
    monkeypatch.setattr(wc, "remote_mounts", lambda: frozenset({os.path.normpath(tmp_path / "OneDrive Org")}))

    full = wc.scan([wc.Root("profile", tmp_path, "full")])
    assert [f.handle for f in full.folders] == ["profile:Code/app"] and full.counts.synced_skipped == 2
    listed = wc.scan([wc.Root("org", tmp_path, "metadata")])  # a metadata root may list them: it opens nothing
    assert {f.handle for f in listed.folders} == {
        "org:Code/app", "org:OneDrive Org/proj", "org:Library/CloudStorage/OneDrive-Org/proj"}


def test_mac_flags_count_as_hidden_and_cloud_only() -> None:
    hidden = SimpleNamespace(st_flags=wc._UF_HIDDEN)
    dataless = SimpleNamespace(st_flags=wc._SF_DATALESS)
    assert wc.stat_attrs(hidden) & wc._HIDDEN and not wc.stat_attrs(hidden) & wc.CLOUD_ONLY
    assert wc.FileInfo(10, 0, wc.stat_attrs(dataless)).cloud_only  # so it is never hashed or opened
    assert wc.stat_attrs(SimpleNamespace(st_file_attributes=wc._REPARSE)) == wc._REPARSE
    assert wc.stat_attrs(SimpleNamespace()) == 0


def test_mountinfo_lists_only_network_and_fuse_mount_points() -> None:
    text = (
        "22 1 259:2 / / rw,relatime shared:1 - ext4 /dev/nvme0n1p2 rw\n"
        "88 22 0:52 / /home/me/OneDrive\\040Org rw,nosuid - fuse.rclone Org: rw,user_id=1000\n"
        "90 22 0:60 / /mnt/share rw - cifs //server/share rw\n"
        "91 22 0:61 / /run/user/1000 rw - tmpfs tmpfs rw\n"
    )
    assert wc.parse_mountinfo(text) == {os.path.normpath("/home/me/OneDrive Org"), os.path.normpath("/mnt/share")}


def test_a_worktree_pointer_file_is_not_listed(tmp_path: Path) -> None:
    """A linked worktree whose repository is gone: git cannot read it, and its .git file is not content."""
    _write(tmp_path / "orphan", {".git": "gitdir: Z:/gone/.git/worktrees/orphan\n", "package.json": "{}"})
    folder = wc.scan([wc.Root("local", tmp_path, "full")]).folders[0]
    assert folder.kind == "git" and not folder.identity.readable and set(folder.files) == {"package.json"}


def test_remotes_are_normalised_without_credentials() -> None:
    for url in (REMOTE, "git@github.com:owner/alpha.git", "ssh://git@GitHub.com/owner/alpha/",
                "https://github.com/owner/alpha"):
        assert wc.normalise_remote(url) == "github.com/owner/alpha"


def test_roots_file_is_validated(tmp_path: Path) -> None:
    path = tmp_path / "working-copy-roots.json"
    with pytest.raises(ValueError, match="no roots file"):
        wc.load_roots(path)
    bad = [
        ({"roots": []}, "at least one root"),
        ({"roots": [{"label": "x", "path": str(tmp_path), "mode": "full"}]}, "label"),
        ({"roots": [{"label": "pc", "path": "relative", "mode": "full"}]}, "absolute"),
        ({"roots": [{"label": "pc", "path": str(tmp_path), "mode": "everything"}]}, "mode"),
        ({"roots": [{"label": "pc", "path": str(tmp_path), "mode": "full"}] * 2}, "unique"),
    ]
    for data, message in bad:
        path.write_text(json.dumps(data))
        with pytest.raises(ValueError, match=message):
            wc.load_roots(path)
    path.write_text(json.dumps({"roots": [{"label": "pc", "path": str(tmp_path), "mode": "full",
                                           "exclude": ["AppData\\Local"]}]}))
    assert wc.load_roots(path)[0].exclude == {"appdata/local"}


def test_the_cli_scan_writes_findings_the_file_scan_keeps(planted: dict, tmp_path: Path, capsys) -> None:
    db_path = build_index(tmp_path)
    wc.roots_path(db_path).write_text(json.dumps({"agent_logs": [], "roots": [
        {"label": root.label, "path": str(root.path), "mode": root.mode} for root in planted["roots"]]}))
    assert lookup.main(["--index", str(db_path), "copies", "scan", "--verify"]) == 0
    printed = capsys.readouterr().out
    assert "projects: 6 git, 2 other" in printed and "copy groups: 1 (4 folders)" in printed
    assert "org: " in printed and " 0 changed" in printed
    assert "[diverged] Diverged: " in printed and "notes/extra.md" in printed
    assert "    who, profile:Old stuff/Ledger backup 2026: 2 changed files (no record 2)" in printed
    assert "agent session logs: 0 (0 read this time" in printed  # "agent_logs": [] reads none

    conn = index.connect(db_path)
    fs.write_findings(conn, fs.ScanResult((), {}, 0, 0, (), "2026-12-02T12:00:00+00:00"))  # a file scan
    report = lq.findings_report(conn)
    conn.close()
    assert report["overlaps"] == [] and len(report["working_copies"]) == 1
    assert report["working_copies"][0]["locations"][0]["handle"].startswith(("profile:", "org:"))
    assert report["working_copies"][0]["detail"].startswith("Diverged: ")

    inventory = wc.connect_inventory(wc.inventory_path(db_path))
    assert inventory.execute("SELECT count(*) FROM folders").fetchone()[0] == 8
    fingerprint, status, detail = inventory.execute("SELECT fingerprint, status, detail FROM copy_status").fetchone()
    inventory.close()
    assert fingerprint == report["working_copies"][0]["fingerprint"] and status == "diverged"
    assert {pair["basis"] for pair in json.loads(detail)["pairs"]} == {"commits", "files"}


def test_compare_snapshots_tells_a_download_from_sync_changes():
    cloud, local = wc.CLOUD_ONLY | 0x20, 0x20
    folder = wc._DIRECTORY | wc.CLOUD_ONLY
    before = {"a.docx": (10, 1, cloud), "b.docx": (10, 1, local), "c.docx": (5, 1, local), "Shared": (0, 1, folder)}
    after = {"a.docx": (10, 2, local), "b.docx": (12, 2, local), "d.docx": (3, 1, cloud), "Shared": (0, 2, wc._DIRECTORY)}
    diff = wc.compare_snapshots(before, after)
    # A folder that stops being a placeholder is OneDrive's business; only a file becoming local counts as a download.
    assert (diff.added, diff.removed, diff.modified, diff.downloaded) == (1, 1, 3, 1)
    assert diff.total == wc.snapshot_changes(before, after) == 5


def test_verified_scan_accepts_a_sync_but_not_a_download_or_a_flood(tmp_path, monkeypatch):
    org = tmp_path / "org"
    org.mkdir()
    root = wc.Root("org", org, "metadata")
    before = {"org": {"kept.docx": (1, 1, 0x20)}}
    lines: list[str] = []
    afters = iter([
        {"kept.docx": (1, 1, 0x20), "synced.docx": (2, 2, wc.CLOUD_ONLY)},  # one file arrived from the cloud
        {"kept.docx": (1, 2, 0x20)},  # nothing moved
        {f"moved-{n}.docx": (1, 1, 0x20) for n in range(wc.SYNC_TOLERANCE + 1)},  # a mass move mid-scan
    ])
    monkeypatch.setattr(wc, "metadata_snapshot", lambda path: next(afters))
    assert wc.verification_problem([root], before, lines.append) is None
    assert any("accepted 1 changes" in line for line in lines)
    assert wc.verification_problem([root], before, lines.append) is None
    assert "more than the" in wc.verification_problem([root], before, lines.append)
    downloaded = {"org": {"kept.docx": (1, 1, wc.CLOUD_ONLY)}}
    monkeypatch.setattr(wc, "metadata_snapshot", lambda path: {"kept.docx": (1, 1, 0x20)})
    assert "became local" in wc.verification_problem([root], downloaded, lines.append)
