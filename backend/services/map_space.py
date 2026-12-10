"""Positions for the 3D map (plan: "The map as a working tool", slice M1).

The browser only draws. Every position is worked out here, once per set of
points and links, and kept in a small file so reopening the map costs nothing.

- ``map_space`` turns a map summary (``/graph/summary``) into points with
  3D positions inside a sphere of radius 1, and the links between them.
- ``outside_points`` places the scope's outside connections (other projects,
  machines, GitHub, OneDrive) on a ring around that sphere.
- ``point_holding`` says which point holds a file on disk, and
  ``map_overlaps`` shapes the overlap layer into lines between points.
- ``families_space`` places the repeated-code view: each project in a
  family of shared files, and one hub per family joined to its projects.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import platform
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

import networkx as nx

LAYOUT_VERSION = 5
CORE_RADIUS = 0.7
SHELL_RADIUS = 1.05
GROUP_RADIUS = 0.12
KEPT_LAYOUTS = 24
OUTSIDE_RING_RADIUS = 1.6
OUTSIDE_KIND_ORDER = ("project", "github", "machine", "onedrive")
EVIDENCE_PER_LINK = 10
FAMILY_SHELL_RADIUS = 1.0  # projects in the repeated-code view sit on this shell
FAMILY_HUB_SPACING = 0.2  # how far apart family hubs settle between their projects
WORKSPACE_DOCS = "__workspace_docs__"  # the map's point for files at the top of a folder
# platform.system() names, as the outside scan names machines.
MACHINE_NAMES = {"Windows": "Windows", "Darwin": "Mac", "Linux": "Linux"}

Position = tuple[float, float, float]


def layout_key(point_ids: Sequence[str], edges: Sequence[Mapping]) -> str:
    """A stable key for one set of points and weighted links."""
    parts = [f"v{LAYOUT_VERSION}", *sorted(point_ids)]
    parts += sorted(f"{e['source']}|{e['target']}|{int(e.get('weight') or 0)}" for e in edges)
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()[:20]


def _sphere_points(count: int, radius: float) -> list[Position]:
    """Evenly spread points on a sphere (Fibonacci spiral)."""
    if count == 1:
        return [(radius, 0.0, 0.0)]  # to the side, not between the viewer and the centre
    golden = math.pi * (3 - math.sqrt(5))
    points = []
    for index in range(count):
        y = 1 - 2 * (index + 0.5) / count
        ring = math.sqrt(max(0.0, 1 - y * y))
        angle = golden * index
        points.append((radius * ring * math.cos(angle), radius * y, radius * ring * math.sin(angle)))
    return points


def _spring(graph: nx.Graph, radius: float) -> dict[str, list[float]]:
    """One connected group, centred on the origin, fitted inside ``radius``."""
    nodes = sorted(graph.nodes)
    if len(nodes) == 1:
        return {nodes[0]: [0.0, 0.0, 0.0]}
    raw = nx.spring_layout(graph, dim=3, seed=7, weight="weight", k=1.6 / math.sqrt(len(nodes)), iterations=120)
    centre = [sum(float(p[axis]) for p in raw.values()) / len(raw) for axis in range(3)]
    shifted = {str(n): [float(p[axis]) - centre[axis] for axis in range(3)] for n, p in raw.items()}
    # Fit the typical spread (80th percentile distance) to ``radius`` so one hub
    # or straggler does not bunch the rest; pull any point past 1.35x back in.
    distances = sorted(math.sqrt(sum(c * c for c in p)) for p in shifted.values())
    typical = distances[min(len(distances) - 1, int(0.8 * len(distances)))] or distances[-1] or 1.0
    fitted: dict[str, list[float]] = {}
    for n, p in shifted.items():
        scaled = [c * radius / typical for c in p]
        length = math.sqrt(sum(c * c for c in scaled))
        if length > radius * 1.35:
            scaled = [c * radius * 1.35 / length for c in scaled]
        fitted[n] = scaled
    return fitted


def layout_positions(point_ids: Sequence[str], edges: Sequence[Mapping]) -> dict[str, Position]:
    """3D positions inside a sphere of radius 1.

    The largest linked group fills the middle, with strongly linked points
    closer together. Smaller groups and unlinked points sit on an outer
    shell, so standing apart on the map means nothing links them in.
    """
    ids = sorted(point_ids)
    if not ids:
        return {}
    if len(ids) == 1:
        return {ids[0]: (0.0, 0.0, 0.0)}
    graph = nx.Graph()
    graph.add_nodes_from(ids)
    for edge in edges:
        source, target = str(edge["source"]), str(edge["target"])
        if source in graph and target in graph and source != target:
            graph.add_edge(source, target, weight=math.log1p(max(1, int(edge.get("weight") or 1))))
    groups = sorted((sorted(g) for g in nx.connected_components(graph)), key=lambda g: (-len(g), g[0]))
    placed: dict[str, list[float]] = {}
    if len(groups[0]) > 1:
        placed.update(_spring(graph.subgraph(groups[0]), CORE_RADIUS))
        outer = groups[1:]
    else:
        outer = groups
    anchors = _sphere_points(len(outer), SHELL_RADIUS) if outer else []
    for group, anchor in zip(outer, anchors):
        small = _spring(graph.subgraph(group), GROUP_RADIUS) if len(group) > 1 else {group[0]: [0.0, 0.0, 0.0]}
        for node, p in small.items():
            placed[node] = [p[axis] + anchor[axis] for axis in range(3)]
    return {n: (round(p[0], 4), round(p[1], 4), round(p[2], 4)) for n, p in placed.items()}


class LayoutStore:
    """Layouts kept in one JSON file, newest last, at most ``KEPT_LAYOUTS``."""

    def __init__(self, path: Path, write_json_atomic: Callable[[Path, object], None]) -> None:
        self.path = path
        self.write = write_json_atomic

    def _load(self) -> dict[str, dict[str, list[float]]]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def get_or_make(
        self,
        point_ids: Sequence[str],
        edges: Sequence[Mapping],
        make: Callable[[], dict[str, Position]] | None = None,
        salt: str = "",
    ) -> tuple[dict[str, Position], bool]:
        """Positions for these points and links, and whether they came from the store. ``make`` and ``salt``
        are for a layout other than ``layout_positions``: the salt names it (and anything else it depends on)."""
        key = layout_key(point_ids, edges) + (f"-{hashlib.sha256(salt.encode()).hexdigest()[:8]}" if salt else "")
        kept = self._load()
        found = kept.get(key)
        if isinstance(found, dict) and set(found) == set(point_ids):
            return {k: tuple(v) for k, v in found.items()}, True  # type: ignore[misc]
        positions = make() if make else layout_positions(point_ids, edges)
        kept.pop(key, None)
        kept[key] = {k: list(v) for k, v in positions.items()}
        while len(kept) > KEPT_LAYOUTS:
            kept.pop(next(iter(kept)))
        self.write(self.path, kept)
        return positions, False


def map_space(summary: Mapping, store: LayoutStore) -> dict:
    """Points with positions, links and counts for one level of the map."""
    nodes = [n for n in summary.get("nodes") or [] if n.get("id")]
    point_ids = [str(n["id"]) for n in nodes]
    edges = [e for e in summary.get("edges") or [] if e.get("source") in point_ids and e.get("target") in point_ids]
    positions, kept = store.get_or_make(point_ids, edges)
    points = [
        {
            "id": str(n["id"]),
            "label": str(n.get("label") or n["id"]),
            "kind": str(n.get("group_type") or "group"),
            "items": int(n.get("node_count") or 0),
            "key": int(n.get("key_count") or 0),
            "hidden": int(n.get("hidden_count") or 0),
            "code": int(n.get("code_count") or 0),
            "documents": int(n.get("doc_count") or 0),
            "links": int(n.get("connection_count") or 0),
            "can_open": bool(n.get("is_drillable")),
            "position": list(positions[str(n["id"])]),
        }
        for n in nodes
    ]
    scope = summary.get("workspace_scope") or {}
    return {
        "level": summary.get("level") or "top",
        "folder": summary.get("project"),
        "scope": {
            "name": str(scope.get("profile_name") or ""),
            "root": str(scope.get("root") or ""),
            "chosen": len(scope.get("included_paths") or []),
        },
        "items": int(summary.get("total_nodes") or 0),
        "hidden": int(summary.get("hidden_node_count") or 0),
        "points": points,
        "links": [
            {"source": str(e["source"]), "target": str(e["target"]), "weight": int(e.get("weight") or 0)}
            for e in edges
        ],
        "layout_kept": kept,
    }


def _ring_position(index: int, count: int) -> Position:
    angle = 2 * math.pi * index / max(1, count) + math.pi / 2
    lift = 0.18 if index % 2 else -0.18  # alternate heights so neighbouring labels do not overlap
    return (
        round(OUTSIDE_RING_RADIUS * math.cos(angle), 4),
        lift,
        round(OUTSIDE_RING_RADIUS * math.sin(angle), 4),
    )


def this_machine() -> str | None:
    """The machine the cockpit runs on, named as the outside scan names machines."""
    return MACHINE_NAMES.get(platform.system())


def outside_points(outside: Mapping, point_labels: Mapping[str, str], machine: str | None = None) -> dict:
    """The scope's outside connections as points on a ring around the map.

    ``point_labels`` maps each map point's id to its label. A chosen project
    whose name matches a point links from that point. Otherwise the map shows
    the parts of one project: a mention it makes links from the part whose
    files hold it (by the connection's ``by_folder``), and the rest start at
    the centre of the map (``from`` is null). Two kinds of mention
    are not outside and stay off the ring:

    - a chosen folder naming another chosen folder becomes one entry in
      ``between`` (source is the folder that mentions, target the one named);
    - ``machine``, the computer the chosen folders are on, is counted in
      ``this_machine``.
    """
    by_label = {label.casefold(): point_id for point_id, label in point_labels.items()}
    merged: dict[tuple[str, str], dict] = {}
    hidden_connections = 0
    hidden_mentions = 0
    errors: list[dict] = []
    home = {"label": machine, "mentions": 0, "files": 0} if machine else None
    between: dict[tuple[str, str], dict] = {}
    for project in outside.get("projects") or []:
        errors.extend(project.get("errors") or [])
        start = by_label.get(str(project.get("name") or "").casefold())
        archive = project.get("hidden_archive") or {}
        hidden_connections += int(archive.get("connections") or 0)
        hidden_mentions += int(archive.get("mentions") or 0)
        for connection in project.get("connections") or []:
            kind, target = str(connection.get("kind") or ""), str(connection.get("target") or "")
            if not kind or not target:
                continue
            if home is not None and kind == "machine" and target == machine:
                home["mentions"] += int(connection.get("mentions") or 0)
                home["files"] += int(connection.get("files") or 0)
                continue
            inside = by_label.get(target.casefold()) if kind == "project" else None
            if inside is not None:
                if start is not None and start != inside:
                    _add_between(between, start, inside, project.get("name"), connection)
                continue
            entry = merged.setdefault(
                (kind, target),
                {
                    "id": f"outside:{kind}:{target}",
                    "kind": kind,
                    "label": target,
                    "local_project": connection.get("local_project"),
                    "mentions": 0,
                    "links": [],
                },
            )
            entry["mentions"] += int(connection.get("mentions") or 0)
            entry["links"].extend(_ring_links(start, project.get("name"), connection, point_labels, by_label))
    order = {kind: rank for rank, kind in enumerate(OUTSIDE_KIND_ORDER)}
    ranked = sorted(
        merged.values(),
        key=lambda p: (order.get(p["kind"], len(order)), -p["mentions"], p["label"].casefold()),
    )
    for index, point in enumerate(ranked):
        point["position"] = list(_ring_position(index, len(ranked)))
    return {
        "points": ranked,
        "hidden_archive": {"connections": hidden_connections, "mentions": hidden_mentions},
        "not_git": list(outside.get("not_git") or []),
        "errors": errors,
        "this_machine": home,
        "between": sorted(between.values(), key=lambda b: (-b["mentions"], b["source"], b["target"])),
    }


def _top_folder(file: str) -> str:
    return file.split("/", 1)[0] if "/" in file else ""


def _part_of(folder: str, point_labels: Mapping[str, str], by_label: Mapping[str, str]) -> str | None:
    """The map point for a top folder of the one project the map shows ("" is its top-level files)."""
    if not folder:
        return WORKSPACE_DOCS if WORKSPACE_DOCS in point_labels else None
    return folder if folder in point_labels else by_label.get(folder.casefold())


def _ring_links(
    start: str | None,
    project: object,
    connection: Mapping,
    point_labels: Mapping[str, str],
    by_label: Mapping[str, str],
) -> list[dict]:
    """One connection as ring links: from its folder's point, or split by the parts holding the mentions."""
    evidence = list(connection.get("evidence") or [])

    def link(origin: str | None, mentions: int, files: int, items: list) -> dict:
        return {
            "from": origin,
            "project": project,
            "direction": connection.get("direction"),
            "mentions": mentions,
            "files": files,
            "evidence": items[:EVIDENCE_PER_LINK],
        }

    mentions = int(connection.get("mentions") or 0)
    files = int(connection.get("files") or 0)
    by_folder = connection.get("by_folder") or {}
    if start is not None or not by_folder:
        return [link(start, mentions, files, evidence)]
    parts: dict[str | None, tuple[int, int, list]] = {}
    for folder, counts in by_folder.items():
        origin = _part_of(str(folder), point_labels, by_label)
        held = [item for item in evidence if _top_folder(str(item.get("file") or "")) == folder]
        total, in_files, items = parts.get(origin, (0, 0, []))
        parts[origin] = (total + int(counts["mentions"]), in_files + int(counts["files"]), items + held)
    if len(parts) == 1:
        return [link(next(iter(parts)), mentions, files, evidence)]
    return [
        link(origin, count, in_files, items)
        for origin, (count, in_files, items) in sorted(parts.items(), key=lambda kv: -kv[1][0])
    ]


ROOT_PART = "(root)"  # the part for files directly in the folder the map shows


def point_holding(point_ids: Sequence[str], folder: str | None) -> Callable[[Path], str | None]:
    """Which point holds a file on disk: the deepest chosen folder holding it at the top level, or, inside
    ``folder``, the part named by the file's first folder below it (``(root)`` for a file directly in it)."""
    def key(path: object) -> str:
        return os.path.normcase(os.path.normpath(str(path)))

    if folder is None:
        by_key = sorted(((key(p), p) for p in point_ids), key=lambda kp: -len(kp[0]))

        def top(file: Path) -> str | None:
            here = key(file)
            for folder_key, point in by_key:
                if here == folder_key or here.startswith(folder_key.rstrip(os.sep) + os.sep):
                    return point
            return None
        return top

    base = key(folder).rstrip(os.sep) + os.sep
    parts = {key(p.split("::", 1)[1]): p for p in point_ids if "::" in p}

    def part(file: Path) -> str | None:
        here = key(file)
        if not here.startswith(base):
            return None
        rest = here[len(base):]
        return parts.get(rest.split(os.sep, 1)[0] if os.sep in rest else key(ROOT_PART))
    return part


def map_overlaps(layer: Mapping, point_ids: Sequence[str]) -> dict:
    """The overlap layer (``services.overlap_layer``) for the 3D map: lines between its points, overlap
    inside each point, and per point the findings shared with projects that are not on the map."""
    points = set(point_ids)
    lines, off_map = [], []
    for line in layer.get("lines") or []:
        if line["source"] in points and line["target"] in points:
            lines.append({key: line[key] for key in ("source", "target", "count", "weight", "methods")})
        else:
            off_map.append(line)
    inside = {point: {"count": t["count"], "methods": t["methods"]}
              for point, t in (layer.get("inside") or {}).items() if point in points}
    return {"status": layer.get("status", "ok"), "reason": layer.get("reason"), "lines": lines,
            "inside": inside, "beyond": _beyond(off_map, points)}


def _beyond(lines: Sequence[Mapping], points: set[str]) -> dict[str, dict]:
    """Per point, the findings it shares with projects not on the map, and the projects most shared with."""
    beyond: dict[str, dict] = {}
    for line in lines:
        point, other = (line["source"], line["target"]) if line["source"] in points else (line["target"], line["source"])
        if point not in points:
            continue  # neither end is on the map
        entry = beyond.setdefault(point, {"count": 0, "projects": []})
        entry["count"] += int(line["count"])
        entry["projects"].append({"project": str(other).removeprefix("outside:"), "count": int(line["count"])})
    for entry in beyond.values():
        entry["projects"] = sorted(entry["projects"], key=lambda p: (-p["count"], p["project"]))[:EVIDENCE_PER_LINK]
    return beyond


def _add_between(between: dict, start: str, inside: str, project: object, connection: Mapping) -> None:
    """Record one chosen folder naming another once, whichever side's scan found it."""
    mentioned_by = connection.get("direction") == "mentioned_by"
    source, target = (inside, start) if mentioned_by else (start, inside)
    mentions = int(connection.get("mentions") or 0)
    entry = between.get((source, target))
    if entry is not None and entry["mentions"] >= mentions:
        return
    between[(source, target)] = {
        "source": source,
        "target": target,
        "found_in": project,
        "mentions": mentions,
        "files": int(connection.get("files") or 0),
        "evidence": list(connection.get("evidence") or [])[:EVIDENCE_PER_LINK],
    }


def families_layout(project_ids: Sequence[str], hubs: Mapping[str, Sequence[str]]) -> dict[str, Position]:
    """Projects spread over a shell in the order given (so projects in one folder sit together), and each
    hub settled between the projects it joins: a hub shared by two projects lies between them, one shared
    by many lies near the middle. Hubs push each other apart; the projects stay put."""
    shell = dict(zip(project_ids, _sphere_points(len(project_ids), FAMILY_SHELL_RADIUS)))
    start: dict[str, list[float]] = {p: list(position) for p, position in shell.items()}
    graph = nx.Graph()
    graph.add_nodes_from(shell)
    for hub, members in hubs.items():
        ends = [shell[m] for m in members if m in shell]
        start[hub] = [sum(e[axis] for e in ends) / len(ends) for axis in range(3)] if ends else [0.0, 0.0, 0.0]
        graph.add_node(hub)
        graph.add_edges_from((hub, m) for m in members if m in shell)
    if hubs and shell:
        settled = nx.spring_layout(graph, dim=3, pos=start, fixed=list(shell), k=FAMILY_HUB_SPACING, iterations=200, seed=7)
        start = {str(n): [float(c) for c in p] for n, p in settled.items()}
    return {n: (round(p[0], 4), round(p[1], 4), round(p[2], 4)) for n, p in start.items()}


def _family_positions(projects: Sequence[Mapping], families: Sequence[Mapping], store: LayoutStore) -> dict[str, Position]:
    """Kept positions for the projects that share files (side by side when in the same map folder) and hubs."""
    drawn = [p["id"] for p in sorted(projects, key=lambda p: (p.get("folder") or "\uffff", p["name"])) if p.get("families")]
    id_of = {p["name"]: p["id"] for p in projects}
    hubs = {f["id"]: [id_of[name] for name in f["projects"]] for f in families}
    edges = [{"source": hub, "target": member, "weight": 1} for hub, members in hubs.items() for member in members]
    positions, _ = store.get_or_make(drawn + list(hubs), edges, make=lambda: families_layout(drawn, hubs),
                                     salt="families\n" + "\n".join(drawn))
    return positions


def families_space(answer: Mapping, store: LayoutStore, folder_labels: Mapping[str, str]) -> dict:
    """The repeated-code view (``services.overlap_families``) with positions: the projects that share
    files with another project, and a hub per family joined to its projects. Projects whose only copies
    are inside themselves are listed but not drawn."""
    families = list(answer.get("families") or [])
    projects = []
    for project in answer.get("projects") or []:
        folder = project.get("folder")
        projects.append({**project, "folder_label": folder_labels.get(folder, folder) if folder else None})
    positions = _family_positions(projects, families, store) if families else {}
    return {
        "status": answer.get("status", "ok"),
        "reason": answer.get("reason"),
        "families": [{**f, "position": positions.get(f["id"])} for f in families],
        "projects": [{**p, "position": positions.get(p["id"])} for p in projects],
        "left_off": int(answer.get("left_off") or 0),
    }
