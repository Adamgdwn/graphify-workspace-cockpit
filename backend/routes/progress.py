"""The progress check (plan: "The map as a working tool", slice M8).

- ``GET /progress?refresh=``: what is new and what is gone in the owner's work lists (clean-up, overlapping
  project pairs, copy groups that need a look) since the last check, with the choices recorded since then.
  ``refresh`` checks the clean-up list again instead of using the one kept for an hour.
- ``POST /progress/checked``: keep today's lists as the last check, so the next answer starts from now.

The same answer as ``python -m backend.lookup progress [--mark]``. Only the cockpit's own state is written.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone

from fastapi import APIRouter
from pydantic import BaseModel

try:
    from backend.services import progress as _progress
except ImportError:  # the backend folder run as the working directory
    from services import progress as _progress


@dataclass(frozen=True)
class ProgressDeps:
    inputs: Callable[[bool], _progress.Inputs]
    store: Callable[[], _progress.ProgressStore]
    decided: Callable[[str | None], Mapping[str, int]]
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)


class CheckedRequest(BaseModel):
    refresh: bool = False


def create_progress_router(deps_factory: Callable[[], ProgressDeps]) -> APIRouter:
    router = APIRouter()

    def answer(refresh: bool, mark: bool) -> dict:
        deps = deps_factory()
        at = deps.now().isoformat(timespec="seconds")
        return _progress.progress(deps.store(), deps.inputs(refresh), at, deps.decided, mark=mark)

    @router.get("/progress")
    def progress(refresh: bool = False) -> dict:
        return answer(refresh, mark=False)

    @router.post("/progress/checked")
    def checked(req: CheckedRequest | None = None) -> dict:
        return answer(bool(req and req.refresh), mark=True)

    return router
