"""Outside connections: what a chosen project touches beyond its own folder.

Synthetic repositories only. Real project names stay out of this public repo.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from fastapi.testclient import TestClient

from backend import main
from backend.services.outside_connections import find_projects, outside_connections


def _repo(path: Path, files: dict[str, str], remote: str | None = None) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        target = path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    if remote:
        subprocess.run(["git", "-C", str(path), "remote", "add", "origin", remote], check=True)
    subprocess.run(["git", "-C", str(path), "add", "-A"], check=True)
    return path


def _workspace(tmp_path: Path) -> Path:
    code = tmp_path / "code"
    _repo(
        code / "Bridge Tool",
        {
            "README.md": (
                "# Bridge Tool\n"
                "Runs on the Mac and Linux.\n"
                "Plans live in code/notes/plan.md.\n"
                "Take notes as you go.\n"
                "Pages come from https://github.com/example/site-builder.\n"
                "Synced copies sit in OneDrive.\n"
                "Workflow help: https://docs.github.com/en/actions\n"
            ),
            "tool.py": 'if platform == "Windows":\n    pass\n',
            "archive/old-setup.md": "Windows only. OneDrive held the files.\n",
            ".env.example": "OneDrive=1\n",
            "untracked-later.md": "",
        },
        remote="https://github.com/example/bridge-tool.git",
    )
    (code / "Bridge Tool" / "scratch.md").write_text("Site Builder and OneDrive\n", encoding="utf-8")
    _repo(code / "notes", {"plan.md": "Nothing about other projects.\n"})
    _repo(
        code / "Websites" / "Site Builder",
        {"docs/links.md": "Deploys through the Bridge Tool.\nAlso bridge-tool.\n"},
        remote="git@github.com:example/site-builder.git",
    )
    _repo(code / "99. Archive - Old Site", {"README.md": "Used Bridge Tool once.\n"})
    _repo(code / "agents", {"README.md": "Unrelated.\n"})
    (code / "loose folder").mkdir()
    return code


def _profile(code: Path, *included: str) -> dict:
    return {
        "root": str(code),
        "profile_name": "Bridge Tool Scope",
        "included_paths": [str(code / name) for name in included],
        "excluded_paths": [],
    }


def _by_key(project: dict) -> dict[tuple[str, str, str], dict]:
    return {(c["kind"], c["target"], c["direction"]): c for c in project["connections"]}


def test_find_projects_lists_git_repositories_without_entering_them(tmp_path: Path) -> None:
    code = _workspace(tmp_path)

    projects = {project.name: project for project in find_projects(code)}

    assert set(projects) == {"Bridge Tool", "notes", "Site Builder", "99. Archive - Old Site", "agents"}
    assert projects["Bridge Tool"].github == ("example/bridge-tool",)
    assert projects["Site Builder"].github == ("example/site-builder",)


def test_outside_connections_reads_both_directions_and_hides_archive(tmp_path: Path) -> None:
    code = _workspace(tmp_path)

    result = outside_connections(_profile(code, "Bridge Tool"))

    assert result["projects_found"] == 5
    [project] = result["projects"]
    links = _by_key(project)

    assert links[("github", "example/bridge-tool", "mentions")]["from_remote"] is True
    # A project's GitHub address counts for the project: one point, not two.
    assert ("github", "example/site-builder", "mentions") not in links
    assert links[("project", "Site Builder", "mentions")]["evidence"] == [{"file": "README.md", "line": 5}]
    assert not [key for key in links if key[0] == "github" and key[1].startswith("en/")]

    # Machines come from documentation, not from code that checks the system.
    assert links[("machine", "Mac", "mentions")]["evidence"] == [{"file": "README.md", "line": 2}]
    assert ("machine", "Linux", "mentions") in links
    assert ("machine", "Windows", "mentions") not in links

    # A one-word ordinary name matches only as a path under the parent folder.
    notes = links[("project", "notes", "mentions")]
    assert notes["mentions"] == 1
    assert notes["evidence"] == [{"file": "README.md", "line": 3}]
    # Mentions are also counted by the top folder they are in ("" for the top), for a map of one folder's parts.
    assert notes["by_folder"] == {"": {"mentions": 1, "files": 1}}
    assert ("project", "agents", "mentions") not in links

    # Other projects that mention this one, by folder name or GitHub name.
    incoming = links[("project", "Site Builder", "mentioned_by")]
    assert incoming["mentions"] == 2
    assert incoming["evidence"][0] == {"file": "docs/links.md", "line": 1, "project": "Site Builder"}

    # OneDrive from tracked, non-secret files only.
    assert links[("onedrive", "OneDrive", "mentions")]["evidence"] == [{"file": "README.md", "line": 6}]

    # Archive folders and archived projects are hidden and counted.
    assert ("project", "99. Archive - Old Site", "mentioned_by") not in links
    assert project["hidden_archive"] == {"connections": 2, "mentions": 3}
    assert project["errors"] == []
    assert "held the files" not in json.dumps(result)


def test_outside_connections_covers_projects_inside_a_chosen_folder(tmp_path: Path) -> None:
    code = _workspace(tmp_path)

    result = outside_connections(_profile(code, "Websites", "loose folder"))

    assert [project["name"] for project in result["projects"]] == ["Site Builder"]
    assert result["not_git"] == [str((code / "loose folder").resolve())]
    links = _by_key(result["projects"][0])
    assert links[("project", "Bridge Tool", "mentions")]["mentions"] == 2
    assert links[("project", "Bridge Tool", "mentioned_by")]["evidence"][0]["project"] == "Bridge Tool"


def _shortcut(link: Path, target: Path) -> bool:
    """A junction (Windows) or symbolic link from ``link`` to ``target``; False if neither can be made."""
    try:
        os.symlink(target, link, target_is_directory=True)
        return True
    except OSError:
        pass
    try:
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
        return True
    except (ImportError, OSError):
        return False


def _commit(path: Path) -> None:
    subprocess.run(
        ["git", "-C", str(path), "-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-q", "-m", "start"],
        check=True,
    )


def test_plain_names_working_copies_and_shortcuts_count_for_their_project(tmp_path: Path) -> None:
    code = tmp_path / "code"
    harbor = _repo(
        code / "03. Sites" / "01. Harbor Desk",
        {"README.md": "Harbor Desk is built with the Bridge Tool.\n"},
        remote="https://github.com/example/harbor-desk.git",
    )
    _commit(harbor)
    subprocess.run(["git", "-C", str(harbor), "worktree", "add", "-q", str(code / "03. Sites" / "harbor-fix")], check=True)
    (code / "Apps").mkdir()
    has_shortcut = _shortcut(code / "Apps" / "Harbor Workbench", harbor)
    _repo(
        code / "Apps" / "Bridge Tool",
        {
            "README.md": (
                "# Bridge Tool\n"
                "Feeds Harbor Desk.\n"
                "The app lives in ../Harbor Workbench/.\n"
                "Notes: code/03. Sites/01. Harbor Desk/README.md\n"
                "Source: https://github.com/example/harbor-desk\n"
                "Fixes go in harbor-fix first.\n"
                "A harbor desk is also furniture.\n"
            ),
        },
    )

    projects = {project.name: project for project in find_projects(code)}

    # The worktree and the shortcut are copies of Harbor Desk, not projects of their own.
    assert set(projects) == {"01. Harbor Desk", "Bridge Tool"}
    copies = {copy.name for copy in projects["01. Harbor Desk"].copies}
    assert copies == ({"harbor-fix", "Harbor Workbench"} if has_shortcut else {"harbor-fix"})

    [project] = outside_connections(_profile(code, "Apps/Bridge Tool"))["projects"]
    links = _by_key(project)
    outgoing = links[("project", "01. Harbor Desk", "mentions")]
    lines = [item["line"] for item in outgoing["evidence"]]
    # Plain name (any case), nested path, GitHub address and the worktree's name all count.
    assert lines == ([2, 3, 4, 5, 6, 7] if has_shortcut else [2, 4, 5, 6, 7])
    assert not [key for key in links if key[0] == "github" and key[1] == "example/harbor-desk"]

    # The worktree holds the same file, but it is read once, as Harbor Desk.
    incoming = links[("project", "01. Harbor Desk", "mentioned_by")]
    assert incoming["mentions"] == 1
    assert not [key for key in links if key[1] == "harbor-fix"]


def test_outside_connections_endpoint_keeps_the_result_until_the_scope_changes(
    monkeypatch, tmp_path: Path
) -> None:
    code = _workspace(tmp_path)
    scope_file = tmp_path / "state" / "workspace-scope.json"
    cache_file = tmp_path / "state" / "outside-connections.json"
    monkeypatch.setattr(main, "API_KEY", "")
    monkeypatch.setattr(main, "WORKSPACE_SCOPE_FILE", scope_file)
    monkeypatch.setattr(main, "OUTSIDE_CONNECTIONS_FILE", cache_file)
    client = TestClient(main.app)

    assert client.get("/workspace-scope/outside-connections").status_code == 404

    assert client.put("/workspace-scope", json=_profile(code, "Bridge Tool")).status_code == 200
    first = client.get("/workspace-scope/outside-connections")
    assert first.status_code == 200
    assert [project["name"] for project in first.json()["projects"]] == ["Bridge Tool"]
    assert cache_file.exists()

    calls: list[dict] = []
    monkeypatch.setattr(main, "_outside_connections", lambda profile: calls.append(profile) or {"projects": []})
    assert client.get("/workspace-scope/outside-connections").json() == first.json()
    assert calls == []

    assert client.get("/workspace-scope/outside-connections?refresh=true").json() == {"projects": []}
    assert len(calls) == 1

    assert client.put("/workspace-scope", json=_profile(code, "Websites")).status_code == 200
    client.get("/workspace-scope/outside-connections")
    assert len(calls) == 2


def test_saved_result_is_shared_and_the_agent_answer_is_one_line_per_connection(tmp_path: Path) -> None:
    from backend.lookup import outside_text
    from backend.services.outside_connections import saved_outside_connections

    code = _workspace(tmp_path)
    profile = _profile(code, "Bridge Tool")
    cache = tmp_path / "state" / "outside-connections.json"

    def write(path: Path, data: object) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")

    first = saved_outside_connections(profile, cache, write)
    kept = saved_outside_connections(profile, cache, write, compute=lambda _: {"projects": []})
    assert kept == first
    assert saved_outside_connections(profile, cache, write, refresh=True, compute=lambda _: {"projects": []}) == {
        "projects": []
    }

    text = outside_text(first)
    assert text.splitlines()[0].startswith("Bridge Tool: ")
    assert "<- project Site Builder  2 mentions in 1 files  Site Builder: docs/links.md:1" in text
    assert "-> machine Mac  1 mentions in 1 files  README.md:2" in text
    assert "found only in archive folders are hidden" in text


def test_github_pages_that_are_not_repositories_are_not_read_as_repositories() -> None:
    from backend.services.outside_connections import _github_slug

    assert _github_slug("https://github.com/advisories/GHSA-f88m-g3jw-g9cj") is None
    assert _github_slug("https://github.com/example/site-builder") == "example/site-builder"
