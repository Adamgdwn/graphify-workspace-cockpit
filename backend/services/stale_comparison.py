"""Relative age evidence from the saved Working Copies file comparison."""

from collections import Counter
from collections.abc import Iterable, Iterator
from pathlib import PurePosixPath


def _directories(paths: Iterable[str]) -> Iterator[str]:
    for path in paths:
        for parent in PurePosixPath(path).parents:
            yield str(parent)


def _older_side(older: set[str], blockers: set[str], allow_folders: bool) -> dict:
    folders = []
    if allow_folders and older:
        counts = Counter(_directories(older))
        blocked = set(_directories(blockers))
        folders = [{"path": path, "older_files": count} for path, count in sorted(counts.items())
                   if count >= 2 and path not in blocked]
    return {"files": sorted(older), "folders": folders}


def file_age(pair: dict, here: dict, reference: dict, packages: set[str]) -> dict | None:
    """Return only strict, directional changes. A tied mtime appears on both stored sides."""
    if pair["basis"] != "files":
        return None
    left, right = pair["a_has"], pair["b_has"]
    if pair["b"] == here["handle"]:
        left, right = right, left
    newer_here, newer_there = set(left["newer"]), set(right["newer"])
    release = here["handle"] in packages or reference["handle"] in packages
    if release:
        newer_here.discard("PKG-INFO")
        newer_there.discard("PKG-INFO")
    ties = newer_here & newer_there
    # Older inventories kept the number of unverified comparisons without their paths.
    # A partial listing or an intentional release layout cannot establish a stale subtree.
    allow_folders = (not release and not pair["unconfirmed"]
                     and here["mode"] == reference["mode"] == "full")
    unmatched = set(left["only"]) | set(right["only"])

    def side(copy: dict, older: set[str], opposite: set[str]) -> dict:
        return _older_side(older - opposite, unmatched | opposite,
                           allow_folders and not copy["uncommitted"]
                           and (copy["kind"] != "git" or copy["unpushed"] == 0))

    return {"here": side(here, newer_there, newer_here),
            "in_reference": side(reference, newer_here, newer_there),
            "same_time": sorted(ties)}
