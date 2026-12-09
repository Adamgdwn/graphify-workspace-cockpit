"""Outside connections: what each chosen project touches beyond its own folder.

Owner decision, 2026-12-08 (plan: "Outside connections on the code map"). The
code map shows links inside the scanned folders only. This module reads the
git-tracked text of every project under the scope's parent folder and reports,
for each chosen project:

- other projects it mentions, and other projects that mention it;
- the machines its documentation names (Windows, Mac, Linux);
- GitHub repositories (its git remotes and github.com links);
- OneDrive.

Each connection keeps the files and line numbers it came from, never the text
of the line. Mentions found only in archive folders (any folder whose name
contains the word "archive") are hidden and counted. Secret-like files are not read.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

try:
    from backend.workspace_scope import (
        EXCLUDED_DIR_REASONS,
        MEDIA_EXTENSIONS,
        _onedrive_root_keys,
        _path_is_within,
        _secret_like,
    )
except ModuleNotFoundError:
    from workspace_scope import (  # type: ignore[no-redef]
        EXCLUDED_DIR_REASONS,
        MEDIA_EXTENSIONS,
        _onedrive_root_keys,
        _path_is_within,
        _secret_like,
    )


PROJECT_SEARCH_DEPTH = 3
MAX_FILE_BYTES = 1_000_000
EVIDENCE_LIMIT = 20
GIT_TIMEOUT_SECONDS = 60

DOC_EXTENSIONS = {".md", ".markdown", ".txt", ".rst", ".adoc"}

MACHINE_PATTERNS = {
    "Windows": re.compile(r"\bWindows\b"),
    "Mac": re.compile(r"\b(?:Mac|macOS|MacBook)\b"),
    "Linux": re.compile(r"\bLinux\b"),
}
ONEDRIVE_PATTERN = re.compile(r"\bOneDrive\b", re.IGNORECASE)
GITHUB_URL_PATTERN = re.compile(
    r"(?<![\w.-])(?:www\.)?github\.com[/:]([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?(?=[/\s)\]\"'#?>`,;]|$)",
    re.IGNORECASE,
)
GITHUB_NON_REPO_OWNERS = {
    "orgs", "settings", "features", "marketplace", "topics", "about", "login", "sponsors",
    "advisories", "apps", "collections", "enterprise", "security", "users",
}

# Fixed strings for the quick `git grep` pass that picks candidate files.
MACHINE_PREFILTER = ("Windows", "Mac", "Linux")
ONEDRIVE_PREFILTER = ("OneDrive",)
GITHUB_PREFILTER = ("github.com",)
# Raise when the matching rules change, so kept results are read again.
OUTSIDE_RULES_VERSION = 2


@dataclass(frozen=True)
class Project:
    name: str
    path: Path
    github: tuple[str, ...]  # "owner/repo", from the git remotes

    def matcher(self, parent_name: str) -> re.Pattern[str]:
        """How another file refers to this project.

        A distinctive name (several words, a digit or separator, or an inner
        capital such as "CodeMap") matches on its own. A one-word name that
        could be an ordinary word matches only as part of a path under the
        parent folder.
        """
        alternatives = [_path_form(parent_name, self.name)]
        names = [self.name] if _is_distinctive(self.name) else []
        for slug in self.github:
            repo = slug.split("/", 1)[1]
            if _is_distinctive(repo) or (names and _squash(repo) == _squash(self.name)):
                names.append(repo)
        alternatives.extend(
            r"(?<![\w-])" + re.escape(name) + r"(?![\w-])"
            for name in sorted(set(names), key=len, reverse=True)
        )
        return re.compile("|".join(alternatives), re.IGNORECASE)

    def prefilter(self, parent_name: str) -> tuple[str, ...]:
        terms = {self.name}
        terms.update(slug.split("/", 1)[1] for slug in self.github)
        return tuple(sorted(terms))


@dataclass
class Connection:
    kind: str  # project | machine | github | onedrive
    target: str
    direction: str  # mentions | mentioned_by
    target_path: str | None = None
    local_project: str | None = None
    from_remote: bool = False
    mentions: int = 0
    files: set[str] = field(default_factory=set)
    evidence: list[dict] = field(default_factory=list)

    def add(self, file: str, line: int, *, project: str | None = None) -> None:
        self.mentions += 1
        self.files.add(f"{project}/{file}" if project else file)
        if len(self.evidence) < EVIDENCE_LIMIT:
            item = {"file": file, "line": line}
            if project:
                item["project"] = project
            self.evidence.append(item)

    def to_dict(self) -> dict:
        data = {
            "kind": self.kind,
            "target": self.target,
            "direction": self.direction,
            "mentions": self.mentions,
            "files": len(self.files),
            "evidence": self.evidence,
        }
        if self.target_path:
            data["target_path"] = self.target_path
        if self.local_project:
            data["local_project"] = self.local_project
        if self.from_remote:
            data["from_remote"] = True
        return data


@dataclass
class Hidden:
    connections: set[tuple[str, str, str]] = field(default_factory=set)
    mentions: int = 0


def _squash(name: str) -> str:
    return re.sub(r"[\s_.-]+", "", name).lower()


def _is_distinctive(name: str) -> bool:
    return bool(re.search(r"[\s_.\d-]", name) or re.search(r"[a-z][A-Z]", name))


def _path_form(parent_name: str, name: str) -> str:
    return re.escape(parent_name) + r"[\\/]+" + re.escape(name) + r"(?![\w-])"


ARCHIVE_WORD = re.compile(r"\barchived?\b", re.IGNORECASE)


def _in_archive(folders: Iterable[str]) -> bool:
    """A folder whose name contains the word "archive", such as `archive` or `99. Archive - old site`."""
    return any(ARCHIVE_WORD.search(folder) for folder in folders)


def _is_archive(relative_file: str) -> bool:
    return _in_archive(relative_file.split("/")[:-1])


def _readable(relative_file: str) -> bool:
    parts = [part.lower() for part in relative_file.split("/")]
    suffix = os.path.splitext(parts[-1])[1]
    return suffix not in MEDIA_EXTENSIONS and not _secret_like(parts[-1], parts)


def _git(repo: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        timeout=GIT_TIMEOUT_SECONDS,
        check=False,
    )
    # git grep exits 1 when nothing matched; anything above that is an error.
    if completed.returncode > 1:
        message = completed.stderr.decode("utf-8", "replace").strip().splitlines()
        raise OSError(message[-1] if message else f"git {args[0]} failed")
    return completed.stdout.decode("utf-8", "replace")


def _github_slug(url: str) -> str | None:
    match = GITHUB_URL_PATTERN.search(url.strip())
    if not match or match.group(1).lower() in GITHUB_NON_REPO_OWNERS:
        return None
    repo = match.group(2).rstrip(".")  # a link at the end of a sentence
    return f"{match.group(1)}/{repo}" if repo else None


def _github_remotes(repo: Path) -> tuple[str, ...]:
    try:
        output = _git(repo, "config", "--get-regexp", r"^remote\..*\.url$")
    except (OSError, subprocess.SubprocessError):
        return ()
    slugs = {slug for line in output.splitlines() if (slug := _github_slug(line.split(" ", 1)[-1]))}
    return tuple(sorted(slugs))


def _is_git_repo(path: Path) -> bool:
    return (path / ".git").exists()


def find_projects(parent: Path, *, max_depth: int = PROJECT_SEARCH_DEPTH) -> list[Project]:
    """Git repositories under the parent folder, without entering one repository's folders."""
    found: list[Project] = []
    onedrive_roots = _onedrive_root_keys()

    def walk(folder: Path, depth: int) -> None:
        if _is_git_repo(folder):
            found.append(Project(folder.name, folder, _github_remotes(folder)))
            return
        if depth >= max_depth:
            return
        try:
            with os.scandir(folder) as entries:
                children = sorted(
                    (entry for entry in entries if entry.is_dir(follow_symlinks=False)),
                    key=lambda entry: entry.name.lower(),
                )
        except OSError:
            return
        for entry in children:
            child = Path(entry.path)
            if entry.name.startswith(".") or entry.name in EXCLUDED_DIR_REASONS:
                continue
            if getattr(child, "is_junction", lambda: False)() or os.path.normcase(str(child)) in onedrive_roots:
                continue
            walk(child, depth + 1)

    walk(parent, 0)
    return found


def _candidate_files(repo: Path, terms: Iterable[str]) -> list[str]:
    """Tracked text files that contain any of the terms (case ignored)."""
    args = ["grep", "-l", "-I", "-i", "-F", "-z"]
    for term in terms:
        args.extend(["-e", term])
    output = _git(repo, *args)
    return [name for name in output.split("\0") if name and _readable(name)]


def _read_lines(repo: Path, relative_file: str) -> list[str] | None:
    path = repo / relative_file
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return None
        return path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None


def chosen_projects(profile: Mapping, projects: list[Project]) -> tuple[list[Project], list[str]]:
    """The projects a saved scope covers, and included folders that are not inside any git project."""
    root = Path(str(profile["root"])).expanduser().resolve()
    excluded = [Path(str(path)).expanduser().resolve() for path in profile.get("excluded_paths", [])]
    chosen: dict[Path, Project] = {}
    not_git: list[str] = []
    for raw in profile.get("included_paths") or []:
        included = Path(str(raw)).expanduser().resolve()
        if not _path_is_within(included, root):
            continue
        matches = [
            project
            for project in projects
            if project.path == included
            or _path_is_within(included, project.path)
            or _path_is_within(project.path, included)
        ]
        if not matches:
            not_git.append(str(included))
        for project in matches:
            if any(project.path == path or _path_is_within(project.path, path) for path in excluded):
                continue
            chosen[project.path] = project
    return sorted(chosen.values(), key=lambda project: project.name.lower()), not_git


class _Collector:
    def __init__(self) -> None:
        self.visible: dict[tuple[str, str, str], Connection] = {}
        self.hidden = Hidden()

    def add(
        self,
        template: Connection,
        file: str,
        line: int,
        *,
        project: str | None = None,
        archived: bool = False,
    ) -> None:
        key = (template.kind, template.target, template.direction)
        if archived or _is_archive(file):
            self.hidden.connections.add(key)
            self.hidden.mentions += 1
            return
        connection = self.visible.get(key)
        if connection is None:
            connection = self.visible[key] = template
        connection.add(file, line, project=project)

    def result(self) -> tuple[list[dict], dict]:
        visible_keys = set(self.visible)
        connections = sorted(
            (connection.to_dict() for connection in self.visible.values()),
            key=lambda item: (item["kind"], item["direction"], -item["mentions"], item["target"].lower()),
        )
        hidden_only = self.hidden.connections - visible_keys
        return connections, {
            "connections": len(hidden_only),
            "mentions": self.hidden.mentions,
        }


def _outgoing(
    project: Project,
    others: list[Project],
    parent_name: str,
    github_owners: dict[str, Project],
    archived: Mapping[Path, bool],
    collector: _Collector,
) -> None:
    for slug in project.github:
        collector.visible.setdefault(
            ("github", slug, "mentions"),
            Connection("github", slug, "mentions", from_remote=True),
        )

    matchers = [(other, other.matcher(parent_name)) for other in others]
    terms = [*MACHINE_PREFILTER, *ONEDRIVE_PREFILTER, *GITHUB_PREFILTER]
    for other in others:
        terms.extend(other.prefilter(parent_name))

    for relative_file in _candidate_files(project.path, terms):
        lines = _read_lines(project.path, relative_file)
        if lines is None:
            continue
        is_doc = os.path.splitext(relative_file)[1].lower() in DOC_EXTENSIONS
        for number, text in enumerate(lines, start=1):
            for other, matcher in matchers:
                if matcher.search(text):
                    collector.add(
                        Connection("project", other.name, "mentions", target_path=str(other.path)),
                        relative_file,
                        number,
                        archived=archived[other.path],
                    )
            if is_doc:
                for machine, pattern in MACHINE_PATTERNS.items():
                    if pattern.search(text):
                        collector.add(Connection("machine", machine, "mentions"), relative_file, number)
            if ONEDRIVE_PATTERN.search(text):
                collector.add(Connection("onedrive", "OneDrive", "mentions"), relative_file, number)
            for match in GITHUB_URL_PATTERN.finditer(text):
                slug = _github_slug(match.group(0))
                if not slug or slug in project.github:
                    continue
                local = github_owners.get(slug.lower())
                collector.add(
                    Connection("github", slug, "mentions", local_project=local.name if local else None),
                    relative_file,
                    number,
                )


def _incoming(
    project: Project,
    others: list[Project],
    parent_name: str,
    archived: Mapping[Path, bool],
    collector: _Collector,
) -> list[dict]:
    matcher = project.matcher(parent_name)
    terms = project.prefilter(parent_name)
    errors: list[dict] = []
    for other in others:
        try:
            candidates = _candidate_files(other.path, terms)
        except (OSError, subprocess.SubprocessError) as exc:
            errors.append({"project": other.name, "error": str(exc)})
            continue
        for relative_file in candidates:
            lines = _read_lines(other.path, relative_file)
            if lines is None:
                continue
            for number, text in enumerate(lines, start=1):
                if matcher.search(text):
                    collector.add(
                        Connection("project", other.name, "mentioned_by", target_path=str(other.path)),
                        relative_file,
                        number,
                        project=other.name,
                        archived=archived[other.path],
                    )
    return errors


def outside_connections(profile: Mapping, *, projects: list[Project] | None = None) -> dict:
    """Outside connections of every project the saved scope covers."""
    root = Path(str(profile["root"])).expanduser().resolve()
    projects = projects if projects is not None else find_projects(root)
    chosen, not_git = chosen_projects(profile, projects)
    github_owners = {slug.lower(): project for project in projects for slug in project.github}
    archived = {
        project.path: _in_archive(project.path.relative_to(root).parts) if _path_is_within(project.path, root) else False
        for project in projects
    }

    results: list[dict] = []
    for project in chosen:
        others = [other for other in projects if other.path != project.path]
        collector = _Collector()
        errors: list[dict] = []
        try:
            _outgoing(project, others, root.name, github_owners, archived, collector)
        except (OSError, subprocess.SubprocessError) as exc:
            errors.append({"project": project.name, "error": str(exc)})
        errors.extend(_incoming(project, others, root.name, archived, collector))
        connections, hidden = collector.result()
        results.append({
            "name": project.name,
            "path": str(project.path),
            "github": list(project.github),
            "connections": connections,
            "hidden_archive": hidden,
            "errors": errors,
        })

    return {
        "root": str(root),
        "profile_name": profile.get("profile_name"),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "projects_found": len(projects),
        "projects": results,
        "not_git": not_git,
    }


def saved_outside_connections(
    profile: Mapping,
    cache_file: Path,
    write_json_atomic: Callable[[Path, object], None],
    *,
    refresh: bool = False,
    compute: Callable[[Mapping], dict] | None = None,
) -> dict:
    """The outside connections of ``profile``, kept in ``cache_file`` until the scope changes.

    Reading the files takes several seconds, so the cockpit, the 3D map and the
    agent command all share this kept result; ``refresh`` reads them again, and
    so does a change of ``OUTSIDE_RULES_VERSION``.
    """
    if not refresh:
        try:
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cached = None
        if (
            isinstance(cached, dict)
            and cached.get("rules") == OUTSIDE_RULES_VERSION
            and cached.get("profile") == profile
            and isinstance(cached.get("result"), dict)
        ):
            return cached["result"]
    result = (compute or outside_connections)(profile)
    write_json_atomic(cache_file, {"rules": OUTSIDE_RULES_VERSION, "profile": profile, "result": result})
    return result
