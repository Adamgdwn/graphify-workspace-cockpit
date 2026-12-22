"""One refresh for the map's points and lines, and what it covered (plan: "The map as a working tool", slice R1).

The map's points come from the graph build; the lines between them come from the lookup index's copy check.
They used to be run apart, over different folders. After a scoped build, ``refresh_lookup`` brings the index
and the copy check up to date for the same folders, and ``coverage`` says which chosen folders are on the
map, which were skipped and why, and which were compared for copies.

An indexed project outside the chosen folders is never removed: agents look things up in it. A project that
is already indexed keeps the graph file it was indexed from, so its own refresh keeps working. A chosen
folder that is not indexed yet is added with the graph the cockpit built, less what is excluded on Scope and
less the indexed projects inside it, so a lookup does not list the same code twice.
"""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Callable, Iterable, Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path

from . import findings as fs
from . import lookup_index as li
from . import lookup_query as lq

LOOKUP_GRAPH_NAME = "lookup-graph.json"  # beside a folder's graph build: the copy given to the lookup index
NOTHING_TO_MAP = "nothing to map (Graphify found no code or documents it can read)"
NOT_RECORDED = "this map was made before skipped folders were recorded; refresh it to see why"
HIDDEN_ONLY = "only hidden items (tests, archive copies and other low-signal items)"
NOT_COMPARED = "not compared for copies yet"
NO_TEXT_FILES = "no text files to compare"

Report = Callable[[str, "str | None", "int | None", "int | None"], None]  # phase, folder, number, total


@dataclass(frozen=True)
class ChosenFolder:
    """One chosen folder after the map build. ``graph`` is its filtered graph, None when it was skipped."""

    path: Path
    graph: Path | None
    build_dir: Path


@dataclass(frozen=True)
class IndexState:
    """What the lookup index holds and what its last copy check read."""

    roots: dict[str, Path] = field(default_factory=dict)
    compared: dict[str, int | None] = field(default_factory=dict)  # None: compared, number not recorded
    stopped: frozenset[str] = frozenset()
    checked_at: str | None = None
    semantic: str = "off"


def _key(path: object) -> str:
    return os.path.normcase(os.path.realpath(str(path)))


def _inside(path: object, folder: object) -> bool:
    """``path`` is strictly inside ``folder``."""
    return _key(path).startswith(_key(folder).rstrip(os.sep) + os.sep)


# ------------------------------------------------------------------ refresh


def refresh_lookup(
    index_file: Path,
    folders: Sequence[ChosenFolder],
    *,
    excluded: Iterable[Path] = (),
    semantic: Callable[[str], fs.SemanticTier | None] = lambda earlier: None,
    write_json: Callable[[Path, object], None],
    report: Report = lambda phase, folder, number, total: None,
) -> dict[str, str]:
    """Bring the index and the copy check up to date for ``folders``.

    ``semantic`` gives the similar-meaning tier to use, from the last check's status line, so a check that
    had it keeps it. Returns the problems by folder path; the key ``""`` is a problem with the whole step.
    """
    problems: dict[str, str] = {}
    try:
        manifest = fs.load_manifest(fs.manifest_path(index_file))
        with closing(li.connect(index_file)) as conn:
            for number, folder in enumerate(folders, start=1):
                report("index", folder.path.name, number, len(folders))
                problem = _index_folder(conn, folder, write_json)
                if problem:
                    problems[str(folder.path)] = problem
            if conn.execute("SELECT count(*) FROM repos").fetchone()[0]:
                report("copies", None, None, None)
                earlier = dict(conn.execute("SELECT key, value FROM findings_scan")).get("semantic", "off")
                fs.scan(conn, manifest, semantic(earlier), excluded)
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
        problems[""] = f"the copy check did not finish: {error}"
    return problems


def _index_folder(conn: sqlite3.Connection, folder: ChosenFolder, write_json: Callable[[Path, object], None]) -> str | None:
    """Refresh the indexed projects in one chosen folder, adding the folder itself when it is not indexed."""
    rows = [(name, Path(root), Path(graph)) for name, root, graph in
            conn.execute("SELECT name, root, graph_path FROM repos ORDER BY name").fetchall()]
    own = next((row for row in rows if _key(row[1]) == _key(folder.path)), None)
    inner = [row for row in rows if _inside(row[1], folder.path)]
    built: Path | None = None
    if folder.graph is not None:
        built = folder.build_dir / LOOKUP_GRAPH_NAME
        write_json(built, _without(folder.graph, folder.path, [root for _, root, _ in inner]))
    failed = []
    for name, root, graph in inner:
        failed += _build(conn, name, root, graph)
    if own is not None:
        failed += _build(conn, own[0], own[1], own[2] if own[2].is_file() or built is None else built)
    elif built is not None:
        failed += _build(conn, _free_name(folder.path, {name for name, _, _ in rows}), folder.path, built)
    return "; ".join(failed) or None


def _build(conn: sqlite3.Connection, name: str, root: Path, graph: Path) -> list[str]:
    """Index one project; a failure keeps its earlier rows and is returned as a one-item list."""
    try:
        li.build_repo(conn, name, root, graph)
    except (OSError, ValueError) as error:
        return [f"{name}: lookup not refreshed: {error}"]
    return []


def _free_name(folder: Path, taken: set[str]) -> str:
    """The folder's name, with its parent's name in front when another project already has it."""
    candidates = [folder.name, f"{folder.parent.name}-{folder.name}"]
    number = 2
    while candidates[-1] in taken:
        candidates.append(f"{folder.parent.name}-{folder.name}-{number}")
        number += 1
    return next(name for name in candidates if name not in taken)


def _without(graph_file: Path, folder: Path, inner: Sequence[Path]) -> dict:
    """The folder's graph without the parts that indexed projects inside it already hold."""
    graph = json.loads(graph_file.read_text(encoding="utf-8"))
    if not inner:
        return graph
    prefixes = tuple(_key(root).rstrip(os.sep) + os.sep for root in inner)

    def kept(node: Mapping) -> bool:
        source = str(node.get("source_file") or "")
        return not source or not os.path.normcase(os.path.normpath(os.path.join(base, source))).startswith(prefixes)

    base = _key(folder)
    nodes = [node for node in graph["nodes"] if kept(node)]
    ids = {node["id"] for node in nodes}
    links = [link for link in graph["links"] if link["source"] in ids and link["target"] in ids]
    return {**graph, "nodes": nodes, "links": links}


# ----------------------------------------------------------------- coverage


def read_index_state(index_file: Path) -> IndexState:
    """The indexed projects and what the last copy check read. Empty when there is no readable index."""
    conn = lq.open_index(index_file)
    if conn is None:
        return IndexState()
    with closing(conn):
        try:
            roots = {name: Path(root) for name, root in conn.execute("SELECT name, root FROM repos")}
            scan = dict(conn.execute("SELECT key, value FROM findings_scan").fetchall())
            checked = [name for (name,) in conn.execute("SELECT DISTINCT repo FROM finding_checks")]
        except sqlite3.DatabaseError:
            return IndexState()
    if "compared" in scan:
        compared: dict[str, int | None] = dict(json.loads(scan["compared"]))
    else:  # a check from before the numbers were recorded
        unlisted = set(filter(None, scan.get("unlisted", "").split(",")))
        compared = {name: None for name in checked if name not in unlisted}
    return IndexState(roots, compared, frozenset(json.loads(scan.get("stopped", "[]"))),
                      scan.get("scanned_at"), scan.get("semantic", "off"))


def coverage(scope: Mapping | None, state: IndexState, point_of: Callable[[Path], str | None] | None) -> dict | None:
    """Which chosen folders the map covers, from the map's scope record (``_meta.workspace_scope``).

    ``point_of`` gives the point that holds a folder on the level shown, or is None where the points are
    not folders. None is returned for a map that was not made from chosen folders.
    """
    if not scope or not scope.get("included_paths"):
        return None
    record = scope.get("coverage")
    recorded = isinstance(record, Mapping)
    skipped = {item["path"]: item["reason"] for item in record["skipped"]} if recorded else {}
    problems = record.get("lookup_problems") or {} if recorded else {}
    paths = [*record["mapped"], *skipped] if recorded else list(scope["included_paths"])
    folders = [
        {"path": path, "name": Path(path).name, **_mapped(path, skipped.get(path), recorded, point_of),
         **_copies(path, state, problems.get(path) or skipped.get(path))}
        for path in paths
    ]
    folders.sort(key=lambda f: f["name"].lower())
    return {
        "recorded": recorded, "folders": folders,
        "mapped": sum(f["mapped"] for f in folders),
        "checked": sum(f["copies"] == "checked" for f in folders),
        "checked_at": state.checked_at,
        "note": problems.get("") or _semantic_note(state.semantic),
    }


def _semantic_note(semantic: str) -> str | None:
    return f"the similar-meaning check was {semantic}" if semantic.startswith("not run") else None


def _mapped(path: str, skipped: str | None, recorded: bool, point_of: Callable[[Path], str | None] | None) -> dict:
    """Whether a chosen folder is on the map, and why it is not or has no point on the level shown."""
    if skipped is not None:
        return {"mapped": False, "reason": skipped}
    has_point = point_of is not None and point_of(Path(path)) is not None
    if has_point or point_of is None:
        return {"mapped": recorded or has_point, "reason": None}
    return {"mapped": recorded, "reason": HIDDEN_ONLY if recorded else NOT_RECORDED}


def _copies(path: str, state: IndexState, why_not: str | None) -> dict:
    """Whether a chosen folder was compared for copies: ``checked``, ``partly`` or ``not_checked``, and why."""
    own = next((name for name, root in state.roots.items() if _key(root) == _key(path)), None)
    names = [name for name, root in state.roots.items() if name == own or _inside(root, path)]
    read = [name for name in names if name in state.compared]
    counts = [state.compared[name] for name in read]
    files = None if None in counts else sum(count or 0 for count in counts)

    def answer(copies: str, reason: str | None) -> dict:
        return {"copies": copies, "copies_reason": reason, "files_compared": files if read else 0}

    if not read:
        return answer("not_checked", why_not or NOT_COMPARED)
    if files == 0:
        return answer("not_checked", NO_TEXT_FILES)
    left_out = sorted(set(names) - set(read))
    if own is None:
        return answer("partly", f"only the indexed projects inside it: {', '.join(sorted(read))}")
    if left_out:
        return answer("partly", f"not compared: {', '.join(left_out)}")
    stopped = sorted(state.stopped.intersection(read))
    if stopped:
        return answer("partly", f"only the first {fs.MAX_FOLDER_FILES:,} files were compared")
    return answer("checked", None)
