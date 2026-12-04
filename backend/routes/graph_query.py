"""``POST /api/graph/query``: the lookup tools over HTTP (read-only).

The body is one tool request, chosen by its ``tool`` field (search, trace,
impact or findings); see ``backend/services/lookup_tools.py``. Every answer is
HTTP 200, including "not indexed" and "nothing found", because those are
answers; invalid requests are 422. The existing API key and rate limit apply.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
import sqlite3
from typing import Annotated

from fastapi import APIRouter, Body, HTTPException, Query
from pydantic import BaseModel, Field, ValidationError

try:
    from backend.services.lookup_tools import QueryRequest, answer_payload, run_query
    from backend.services.document_evidence import document_map
    from backend.services.document_changes import change_report, example_index, listing_path
except ModuleNotFoundError:  # launched from inside backend/ (uvicorn main:app)
    from services.lookup_tools import QueryRequest, answer_payload, run_query
    from services.document_evidence import document_map
    from services.document_changes import change_report, example_index, listing_path


class DocumentSelection(BaseModel):
    handle: str = Field(min_length=1, max_length=4096)


def create_graph_query_router(index_file: Callable[[], Path]) -> APIRouter:
    router = APIRouter()

    @router.get("/api/documents/changes")
    def changes(example: bool = False, q: Annotated[str, Query(max_length=500)] = "",
                offset: Annotated[int, Query(ge=0)] = 0, limit: Annotated[int, Query(ge=1, le=100)] = 40) -> dict:
        try:
            live = index_file()
            sample = example_index(live)
            report = change_report(sample if example else live, q.strip(), offset, limit)
            return {**report, "example_available": listing_path(sample).is_file()}
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(503, "The saved document comparison could not be read.") from exc

    @router.post("/api/graph/query")
    def graph_query(request: Annotated[QueryRequest, Body()]) -> dict:
        return answer_payload(run_query(request, index_file()))

    @router.post("/api/documents/evidence")
    def evidence(request: DocumentSelection, example: bool = False) -> dict:
        try:
            index = index_file()
            result = document_map(example_index(index) if example else index, request.handle)
        except (OSError, ValidationError) as exc:
            raise HTTPException(503, "The private evidence catalog could not be read.") from exc
        if result is None:
            raise HTTPException(404, "This document is absent from the latest listing.")
        return result

    return router
