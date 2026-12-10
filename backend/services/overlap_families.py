"""Repeated code: overlap findings grouped by the set of projects that hold a copy.

One overlap finding records every place a copy lives. Findings held by exactly the same
projects form a family: "80 files, each in the same 14 projects" reads as one template copied
14 times, where lines between pairs of folders would draw 91 separate lines and hide that.
Families are ranked by their extra copies (every copy past the first), the copies a clean-up
could remove. A finding with every copy inside one project is counted for that project only.

Which findings count (known and dismissed ones are not) and which map folder holds a project
are the caller's rules, passed in as ``include`` and ``folder_of``.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from pathlib import PurePosixPath

FAMILY_PREFIX = "family:"
PROJECT_PREFIX = "project:"
FILES_PER_FAMILY = 200  # listed per family; every fingerprint is still returned for marking the family


def family_id(projects: Iterable[str]) -> str:
    """A stable id for one set of projects."""
    return FAMILY_PREFIX + hashlib.sha256("\n".join(sorted(projects)).encode()).hexdigest()[:12]


def _file_name(path: str) -> str:
    return PurePosixPath(str(path).replace("\\", "/")).name


def _folder(path: str) -> str:
    """The last two folders above a file, the part that says what kind of file it is."""
    parts = PurePosixPath(str(path).replace("\\", "/")).parent.parts
    return "/".join(parts[-2:])


def _family(projects: frozenset[str], found: list[Mapping]) -> dict:
    copies = sum(len(f.get("locations") or ()) for f in found)
    names = Counter(_file_name(f["locations"][0]["path"]) for f in found)
    folders = Counter(_folder(f["locations"][0]["path"]) for f in found)
    files = sorted(found, key=lambda f: (_file_name(f["locations"][0]["path"]).lower(), str(f["fingerprint"])))
    return {
        "id": family_id(projects),
        "projects": sorted(projects),
        "files": len(found),
        "copies": copies,
        "extra_copies": copies - len(found),
        "methods": dict(Counter(str(f.get("method") or "") for f in found).most_common()),
        "names": [name for name, _ in names.most_common(3)],
        "folders": [{"folder": folder, "files": n} for folder, n in folders.most_common(3) if folder],
        "listed": [
            {
                "fingerprint": str(f["fingerprint"]),
                "method": str(f.get("method") or ""),
                "name": _file_name(f["locations"][0]["path"]),
                "places": [{"project": str(loc["repo"]), "path": str(loc["path"])} for loc in f["locations"]],
            }
            for f in files[:FILES_PER_FAMILY]
        ],
        "fingerprints": [str(f["fingerprint"]) for f in files],
    }


def _group(findings: Iterable[Mapping], include: Callable[[Mapping], bool]) -> tuple[dict[frozenset[str], list[Mapping]], Counter]:
    """Included findings by the set of projects holding a copy; one-project findings only counted, per project."""
    groups: dict[frozenset[str], list[Mapping]] = {}
    inside: Counter = Counter()
    for finding in findings:
        if not include(finding):
            continue
        projects = frozenset(str(loc["repo"]) for loc in finding.get("locations") or ())
        if len(projects) == 1:
            inside[next(iter(projects))] += 1
        elif projects:
            groups.setdefault(projects, []).append(finding)
    return groups, inside


def overlap_families(
    findings: Iterable[Mapping],
    *,
    include: Callable[[Mapping], bool],
    folder_of: Callable[[str], str | None],
) -> dict:
    """Families of findings shared by two or more projects, most extra copies first.

    A family with no project in the map's folders (``folder_of`` gives None for all of them) is
    left out and counted in ``left_off``.
    """
    groups, inside = _group(findings, include)
    families: list[dict] = []
    left_off = 0
    for projects, found in groups.items():
        if any(folder_of(p) is not None for p in projects):
            families.append(_family(projects, found))
        else:
            left_off += len(found)
    families.sort(key=lambda f: (-f["extra_copies"], -f["files"], f["id"]))
    in_families: Counter = Counter(p for f in families for p in f["projects"])
    shown = set(in_families) | {p for p in inside if folder_of(p) is not None}
    return {
        "families": families,
        "projects": [
            {"id": PROJECT_PREFIX + p, "name": p, "folder": folder_of(p), "families": in_families[p], "inside": inside[p]}
            for p in sorted(shown)
        ],
        "left_off": left_off,
    }
