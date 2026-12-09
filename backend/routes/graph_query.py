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
from threading import Lock
from contextlib import closing
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import APIRouter, Body, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

try:
    from backend.config import CORS_ORIGINS
    from backend.services.business_documents import refresh_listing
    from backend.services.document_text import refresh_text
    from backend.services.lookup_index import connect as connect_index
    from backend.services.lookup_tools import QueryRequest, answer_payload, run_query
    from backend.services.document_evidence import document_map, saved_document_maps
    from backend.services.document_changes import change_report, example_index, listing_path
except ModuleNotFoundError:  # launched from inside backend/ (uvicorn main:app)
    from config import CORS_ORIGINS
    from services.business_documents import refresh_listing
    from services.document_text import refresh_text
    from services.lookup_index import connect as connect_index
    from services.lookup_tools import QueryRequest, answer_payload, run_query
    from services.document_evidence import document_map, saved_document_maps
    from services.document_changes import change_report, example_index, listing_path


class DocumentSelection(BaseModel):
    handle: str = Field(min_length=1, max_length=4096)


class DocumentScanRequest(BaseModel):
    """The cockpit always verifies and uses the server's existing configuration."""

    model_config = ConfigDict(extra="forbid")


def _local_cockpit(request: Request) -> bool:
    loopback = {"localhost", "127.0.0.1", "::1"}
    if not request.client or request.client.host not in loopback or request.url.hostname not in loopback:
        return False
    if any(h == "forwarded" or h.startswith("x-forwarded-") for h in request.headers):
        return False
    same_origin = f"{request.url.scheme}://{request.url.netloc}"
    origin = request.headers.get("origin")
    if origin is None:
        return request.method == "GET"  # A same-origin report read can omit Origin.
    return (origin in CORS_ORIGINS or origin == same_origin) and urlsplit(origin).hostname in loopback


def _read_text(index: Path) -> dict:
    """After a listing scan, read the text of new and changed local documents. A failure here keeps the scan."""
    try:
        with closing(connect_index(index)) as conn:
            run = refresh_text(index, verify=True, report=lambda _: None, index=conn)
    except (ValueError, OSError, sqlite3.Error) as exc:
        return {"text_error": f"The listing is saved, but the document text was not updated: {exc}"}
    return {"text_read": run.read, "text_overlaps": run.findings}


def create_graph_query_router(index_file: Callable[[], Path]) -> APIRouter:
    router = APIRouter()
    scan_lock = Lock()

    @router.post("/api/documents/scan")
    def scan_documents(request: Request, options: DocumentScanRequest) -> dict:
        if not _local_cockpit(request):
            raise HTTPException(403, "Open the live report on the computer running Graphify to scan its folders.")
        if request.query_params:
            raise HTTPException(422, "The scan uses the live document roots configured on this computer.")
        if not scan_lock.acquire(blocking=False):
            raise HTTPException(409, "A document scan is already running. Reload the report once it finishes.")
        try:
            scan = refresh_listing(index_file(), verify=True, report=lambda _: None)
            answer: dict = {"documents": len(scan.documents), "scanned_at": scan.scanned_at}
            answer.update(_read_text(index_file()))
            return answer
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        except (OSError, sqlite3.Error) as exc:
            raise HTTPException(503, "The scan could not finish. Check that the configured folders and local state are available.") from exc
        finally:
            scan_lock.release()

    @router.get("/api/documents/changes")
    def changes(request: Request, example: bool = False, q: Annotated[str, Query(max_length=500)] = "",
                offset: Annotated[int, Query(ge=0)] = 0, limit: Annotated[int, Query(ge=1, le=100)] = 40) -> dict:
        try:
            live = index_file()
            sample = example_index(live)
            report = change_report(sample if example else live, q.strip(), offset, limit)
            return {**report, "example_available": listing_path(sample).is_file(),
                    "can_scan": not example and _local_cockpit(request)}
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(503, "The saved document comparison could not be read.") from exc

    @router.post("/api/graph/query")
    def graph_query(request: Annotated[QueryRequest, Body()]) -> dict:
        return answer_payload(run_query(request, index_file()))

    @router.get("/api/documents/maps")
    def document_maps() -> list[dict[str, str]]:
        try:
            return saved_document_maps(index_file())
        except (OSError, sqlite3.Error, ValidationError) as exc:
            raise HTTPException(503, "The saved document maps could not be read.") from exc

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
