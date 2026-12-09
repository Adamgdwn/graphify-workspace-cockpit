"""Suggestions with cost and benefit (plan: "The map as a working tool", slice M7).

- ``GET /suggestions?waste=KEY`` or ``?a=&b=&item=``: an item's options from the rules, the kept answer from
  the owner's agent login if there is one, and the owner's choice. Costs nothing.
- ``POST /suggestions/ask``: options tailored by the owner's own agent command (Claude Code or Codex, on their
  subscription login, never an API key). Kept, so asking again with the same facts costs nothing;
  ``refresh`` asks again anyway.
- ``PUT /suggestions/choice``: the owner's choice for a clean-up item; ``ignore`` takes it off the list.
  Overlap choices are saved through ``PUT /pairs/decision``.

The cockpit only advises: it never changes, moves or deletes the owner's files.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

try:
    from backend.services import owner_agent
    from backend.services import project_pairs as pp
    from backend.services import suggestions as sg
except ModuleNotFoundError:  # launched from inside backend/ (uvicorn main:app)
    from services import owner_agent
    from services import project_pairs as pp
    from services import suggestions as sg


@dataclass(frozen=True)
class SuggestionDeps:
    waste: Callable[[], dict]  # the kept clean-up answer
    open_index: Callable[[], sqlite3.Connection | None]
    pair_store: Callable[[], pp.DecisionStore]
    store: Callable[[], sg.SuggestionStore]
    choices: Callable[[], sg.ChoiceStore]
    work_dir: Path
    asker: Callable[..., owner_agent.Answer] = field(default=owner_agent.ask)


class ItemRef(BaseModel):
    waste: Optional[str] = Field(default=None, max_length=2000)
    a: Optional[str] = Field(default=None, max_length=300)
    b: Optional[str] = Field(default=None, max_length=300)
    item: Optional[str] = Field(default=None, max_length=600, pattern=r"^(area|file):")


class AskRequest(ItemRef):
    refresh: bool = False


class ChoiceRequest(BaseModel):
    waste: str = Field(min_length=3, max_length=2000)
    choice: Optional[str] = Field(default=None, max_length=40)
    note: str = Field(default="", max_length=500)


def create_suggestions_router(deps_factory: Callable[[], SuggestionDeps]) -> APIRouter:
    router = APIRouter()

    def subject(ref: ItemRef) -> sg.Subject:
        deps = deps_factory()
        try:
            if ref.waste:
                answer = deps.waste()
                return sg.waste_subject(answer, sg.find_waste_item(answer, ref.waste), deps.choices().load())
            if ref.a and ref.b and ref.item:
                conn = deps.open_index()
                if conn is None:
                    raise HTTPException(status_code=409, detail="the lookup index is not built yet")
                try:
                    return sg.pair_subject(conn, deps.pair_store(), ref.a, ref.b, ref.item)
                finally:
                    conn.close()
        except (sg.SuggestionError, pp.PairError) as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        raise HTTPException(status_code=400, detail="name a clean-up item (waste) or an overlap item (a, b and item)")

    @router.get("/suggestions")
    def get_suggestion(waste: Optional[str] = None, a: Optional[str] = None, b: Optional[str] = None,
                       item: Optional[str] = None) -> dict:
        return sg.suggestion(subject(ItemRef(waste=waste, a=a, b=b, item=item)), deps_factory().store())

    @router.post("/suggestions/ask")
    def ask(req: AskRequest) -> dict:
        deps = deps_factory()
        found = subject(req)
        try:
            return sg.ask(found, deps.store(), deps.work_dir, refresh=req.refresh, asker=deps.asker)
        except owner_agent.AgentUnavailable as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        except owner_agent.AgentFailed as error:
            raise HTTPException(status_code=502, detail=f"The agent gave no usable answer: {error}") from error

    @router.put("/suggestions/choice")
    def put_choice(req: ChoiceRequest) -> dict:
        deps = deps_factory()
        key = subject(ItemRef(waste=req.waste)).key
        try:
            return {"key": key, **deps.choices().set(key, req.choice, req.note)}
        except sg.SuggestionError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    return router
