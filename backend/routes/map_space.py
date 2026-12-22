"""Read-only routes for the 3D map (plan: "The map as a working tool", slice M1).

- ``GET /map/space``: one level of the map (folders, or the parts of one
  folder) with positions worked out on the server and kept.
- ``GET /map/outside``: the scope's outside connections on a ring around it.
- ``GET /map/locate``: which point, at each level, holds a search result.
- ``GET /map/about``: what one item, point or link is and what connects it
  (slice M3).
- ``GET /map/elsewhere``: similar items in the folders not chosen (slice M4).
- ``GET /map/overlaps``: lines between the points whose projects share files,
  from the lookup index's overlap findings (the Overlaps screen's pairs).
  Both give ``coverage``: which chosen folders are on the map, which were
  skipped and why, and which were compared for copies (slice R1).
- ``GET /map/families``: the repeated-code view: overlap findings grouped by
  the set of projects holding a copy, placed as project points and family hubs.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from fastapi import APIRouter

try:
    from backend.services.map_space import LayoutStore, families_space, map_space, map_overlaps, outside_points, this_machine
except ModuleNotFoundError:  # launched from inside backend/ (uvicorn main:app)
    from services.map_space import LayoutStore, families_space, map_space, map_overlaps, outside_points, this_machine


@dataclass(frozen=True)
class MapSpaceDeps:
    summary: Callable[[str | None, bool], dict]
    outside_connections: Callable[[bool], dict]
    locate: Callable[[str], dict]
    about: Callable[..., dict]
    elsewhere: Callable[[bool], dict]
    layout_file: Callable[[], Path]
    write_json_atomic: Callable[[Path, object], None]
    # The overlap layer for one level (folder or None) whose points have these ids.
    overlaps: Callable[[str | None, list[str]], Mapping] = lambda folder, point_ids: {"lines": [], "inside": {}}
    # Overlap findings grouped by the projects holding a copy, given the top level's point ids.
    families: Callable[[list[str]], Mapping] = lambda point_ids: {"families": [], "projects": [], "left_off": 0}
    # Which chosen folders are on the map and compared for copies, for one level's point ids.
    coverage: Callable[[str | None, list[str]], Mapping | None] = lambda folder, point_ids: None


def create_map_space_router(deps_factory: Callable[[], MapSpaceDeps]) -> APIRouter:
    router = APIRouter()

    def store(deps: MapSpaceDeps) -> LayoutStore:
        return LayoutStore(deps.layout_file(), deps.write_json_atomic)

    @router.get("/map/space")
    def get_map_space(folder: str | None = None, include_hidden: bool = False) -> dict:
        deps = deps_factory()
        space = map_space(deps.summary(folder, include_hidden), store(deps))
        return {**space, "coverage": deps.coverage(folder, [point["id"] for point in space["points"]])}

    @router.get("/map/outside")
    def get_map_outside(refresh: bool = False) -> dict:
        deps = deps_factory()
        top = deps.summary(None, False)
        labels = {str(n["id"]): str(n.get("label") or n["id"]) for n in top.get("nodes") or [] if n.get("id")}
        return outside_points(deps.outside_connections(refresh), labels, this_machine())

    @router.get("/map/overlaps")
    def get_map_overlaps(folder: str | None = None, include_hidden: bool = False) -> dict:
        """Lines between the points whose files overlap (the lookup index's overlap findings)."""
        deps = deps_factory()
        summary = deps.summary(folder, include_hidden)
        point_ids = [str(n["id"]) for n in summary.get("nodes") or [] if n.get("id")]
        layer = map_overlaps(deps.overlaps(folder, point_ids), point_ids)
        return {**layer, "coverage": deps.coverage(folder, point_ids)}

    @router.get("/map/families")
    def get_map_families() -> dict:
        """Families of files copied into the same projects, most extra copies first, with positions."""
        deps = deps_factory()
        top = deps.summary(None, False)
        labels = {str(n["id"]): str(n.get("label") or n["id"]) for n in top.get("nodes") or [] if n.get("id")}
        return families_space(deps.families(list(labels)), store(deps), labels)

    @router.get("/map/locate")
    def get_map_locate(node_id: str) -> dict:
        return deps_factory().locate(node_id)

    @router.get("/map/about")
    def get_map_about(
        node_id: str | None = None,
        point: str | None = None,
        source: str | None = None,
        target: str | None = None,
        folder: str | None = None,
        include_hidden: bool = False,
    ) -> dict:
        """One item (``node_id``), one point, or the link between ``source`` and ``target``."""
        return deps_factory().about(
            node_id=node_id, point=point, source=source, target=target, folder=folder, include_hidden=include_hidden,
        )

    @router.get("/map/elsewhere")
    def get_map_elsewhere(refresh: bool = False) -> dict:
        """The light check of the folders not chosen; kept for an hour unless ``refresh``."""
        return deps_factory().elsewhere(refresh)

    return router
