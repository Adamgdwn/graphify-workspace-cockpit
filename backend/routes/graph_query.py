"""``POST /api/graph/query``: the lookup tools over HTTP (read-only).

The body is one tool request, chosen by its ``tool`` field (search, trace,
impact or findings); see ``backend/services/lookup_tools.py``. Every answer is
HTTP 200, including "not indexed" and "nothing found", because those are
answers; invalid requests are 422. The existing API key and rate limit apply.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Body

try:
    from backend.services.lookup_tools import QueryRequest, answer_payload, run_query
except ModuleNotFoundError:  # launched from inside backend/ (uvicorn main:app)
    from services.lookup_tools import QueryRequest, answer_payload, run_query


def create_graph_query_router(index_file: Callable[[], Path]) -> APIRouter:
    router = APIRouter()

    @router.post("/api/graph/query")
    def graph_query(request: Annotated[QueryRequest, Body()]) -> dict:
        return answer_payload(run_query(request, index_file()))

    return router
