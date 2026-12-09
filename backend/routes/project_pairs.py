"""Project pairs (plan: "The map as a working tool", slice M5).

- ``GET /pairs``: every pair of indexed projects that share history or overlap.
- ``GET /pairs/detail?a=&b=``: how two projects relate; for one replacing the
  other, what lines up, what only the retiring one has, changes left behind
  and work found only on this machine; for separate ones, what they share.
- ``PUT /pairs/relation``: the owner marks one as replacing the other (with the
  keeper), or the two as separate; ``relation`` null goes back to detection.
- ``PUT /pairs/decision``: the owner's choice for one area or file.

Reads git and the lookup index; writes only the cockpit's own decisions file.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

try:
    from backend.services import project_pairs as pp
except ModuleNotFoundError:  # launched from inside backend/ (uvicorn main:app)
    from services import project_pairs as pp


@dataclass(frozen=True)
class ProjectPairsDeps:
    open_index: Callable[[], sqlite3.Connection | None]
    store: Callable[[], pp.DecisionStore]


class RelationRequest(BaseModel):
    a: str
    b: str
    relation: Optional[pp.OwnerRelation] = None
    keeper: Optional[str] = None


class DecisionRequest(BaseModel):
    a: str
    b: str
    item: str = Field(min_length=6, max_length=600, pattern=r"^(area|file):")
    decision: Optional[pp.Decision] = None
    note: str = Field(default="", max_length=500)


def create_project_pairs_router(deps_factory: Callable[[], ProjectPairsDeps]) -> APIRouter:
    router = APIRouter()

    @contextmanager
    def index() -> Iterator[sqlite3.Connection]:
        conn = deps_factory().open_index()
        if conn is None:
            raise HTTPException(status_code=409, detail="the lookup index is not built yet; run: "
                                                        "python -m backend.lookup index scan")
        try:
            yield conn
        finally:
            conn.close()

    @router.get("/pairs")
    def get_pairs() -> dict:
        with index() as conn:
            return pp.list_pairs(conn, deps_factory().store())

    @router.get("/pairs/detail")
    def get_pair_detail(a: str, b: str) -> dict:
        with index() as conn:
            try:
                return pp.pair_detail(conn, deps_factory().store(), a, b)
            except pp.PairError as error:
                raise HTTPException(status_code=400, detail=str(error)) from error

    @router.put("/pairs/relation")
    def put_relation(req: RelationRequest) -> dict:
        try:
            return deps_factory().store().set_relation(req.a, req.b, req.relation, req.keeper)
        except pp.PairError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @router.put("/pairs/decision")
    def put_decision(req: DecisionRequest) -> dict:
        try:
            return deps_factory().store().set_decision(req.a, req.b, req.item, req.decision, req.note)
        except pp.PairError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    return router
