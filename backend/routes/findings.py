"""``GET /api/findings``: the stored overlaps and gaps for the cockpit (read-only).

Agents use the budgeted ``findings`` tool (``POST /api/graph/query``). The
cockpit needs every finding with its locations and the full
repository-by-check matrix, so this answers from the same stored scan without
a budget. Review status per finding is kept by ``/overlap/status``, keyed by
the finding's fingerprint.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from fastapi import APIRouter

try:
    from backend.services import findings as findings_store
    from backend.services import lookup_query as lq
except ModuleNotFoundError:  # launched from inside backend/ (uvicorn main:app)
    from services import findings as findings_store
    from services import lookup_query as lq


def create_findings_router(index_file: Callable[[], Path]) -> APIRouter:
    router = APIRouter()

    @router.get("/api/findings")
    def get_findings() -> dict:
        path = index_file()
        conn = lq.open_index(path)
        try:
            report = lq.findings_report(conn, baseline=findings_store.load_baseline(findings_store.baseline_path(path)))
        finally:
            if conn is not None:
                conn.close()
        report["check_info"] = {
            name: {"expectation": check.expectation, "action": check.action, "default": check.default}
            for name, check in findings_store.CHECKS.items()
        }
        return report

    return router
