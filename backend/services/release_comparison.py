"""Explain stored pair differences for groups containing unpacked Python source distributions."""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from .working_copy_status import EXAMPLES, path_examples, work_text


def distribution_handles(conn: sqlite3.Connection) -> set[str]:
    # Probe the (folder_id, path) index. A generic build directory or a
    # setup.cfg in a working checkout is insufficient evidence.
    rows = conn.execute(
        "SELECT root, rel FROM folders WHERE kind = 'project' AND EXISTS "
        "(SELECT 1 FROM files WHERE files.folder_id = folders.folder_id AND path = 'PKG-INFO')"
    )
    return {f"{root}:{rel}" for root, rel in rows
            if re.fullmatch(r".+-[0-9][\w.!+]*", PurePosixPath(rel).name, re.ASCII)}


@dataclass(frozen=True)
class SideEvidence:
    work: str = ""
    packaging: str = ""
    omitted: str = ""
    more_paths: dict[str, list[str]] = field(default_factory=dict)

    def description(self) -> str:
        return " · ".join(part for part in (self.work, self.packaging, self.omitted) if part)


def explain_side(side: dict | None, *, distribution: bool, peer_distribution: bool,
                 release_group: bool = True) -> SideEvidence:
    """A lone setup.cfg in a distribution is suggestive. Differences in a shared config always need review."""
    if side is None:
        return SideEvidence()
    if not release_group:
        return SideEvidence(work_text(side))
    package_only = {"PKG-INFO", "setup.cfg"} if distribution else set()
    packaging = [path for path in side["only"] if path in package_only]
    only = [path for path in side["only"] if path not in package_only]
    newer = list(side["newer"])
    if distribution and "PKG-INFO" in newer:
        packaging.append("PKG-INFO")
        newer.remove("PKG-INFO")
    omitted = only if peer_distribution and not distribution else []
    review_paths = {"only": [] if omitted else only, "newer": newer}
    work = work_text({**side, **review_paths})
    package_text = f"likely release packaging ({path_examples(packaging)})" if packaging else ""
    omitted_text = (f"{len(omitted)} source-tree file{'s' if len(omitted) != 1 else ''} "
                    f"absent from the distribution ({path_examples(omitted)})") if omitted else ""
    return SideEvidence(work, package_text, omitted_text,
                        {key: paths for key, paths in review_paths.items() if len(paths) > EXAMPLES})
