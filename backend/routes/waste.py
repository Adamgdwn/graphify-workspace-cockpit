"""The clean-up list (plan: "The map as a working tool", slice M6).

- ``GET /waste?refresh=``: waste in the chosen folders, grouped by kind, each item with its reason and how
  sure. Kept for an hour; ``refresh`` checks again. The same answer as ``python -m backend.lookup waste``.

Read-only toward the owner's folders: removing anything stays with the owner.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from fastapi import APIRouter


@dataclass(frozen=True)
class WasteDeps:
    waste: Callable[[bool], dict]


def create_waste_router(deps_factory: Callable[[], WasteDeps]) -> APIRouter:
    router = APIRouter()

    @router.get("/waste")
    def waste_list(refresh: bool = False) -> dict:
        return deps_factory().waste(refresh)

    return router
