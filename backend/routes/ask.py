"""Ask route: questions answered by the agents' lookup tools over the lookup index.

Ask used to start one Graphify process per question against the cockpit's graph and parse its
printed output. It now sends the same read-only requests the agents use
(`backend/services/lookup_tools.py`), so the owner sees what the agents see:

- query: `search` for the question's words;
- explain: `trace` from the named node in both directions;
- path: `trace` from one node to another.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

try:
    from backend.services import lookup_query as lq
    from backend.services import lookup_tools as lt
except ModuleNotFoundError:  # launched from inside backend/ (uvicorn main:app)
    from services import lookup_query as lq
    from services import lookup_tools as lt

Mode = Literal["query", "path", "explain"]

ASK_BUDGET = 3000  # a person reads more than an agent; items past it are still cut and counted
INDEX_HINT = (
    "Add repositories to the lookup index with `python -m backend.lookup index add <repository folder>` "
    "(see docs/2026-06-16 - integration-guide.md)."
)
_HANDLE = re.compile(r"^(?P<repo>[^:]+):(?P<path>[^:]*)(?::(?P<line>\d+)(?:-\d+)?)?$")


class AskRequest(BaseModel):
    question: str = Field("", max_length=500)
    mode: Mode = "query"
    node_a: str | None = Field(None, max_length=500)
    node_b: str | None = Field(None, max_length=500)


class FollowUp(BaseModel):
    label: str
    mode: Mode
    question: str = ""
    node_a: str | None = None
    node_b: str | None = None


class AskResponse(BaseModel):
    session_id: str
    question: str
    mode_used: Mode
    status: str
    answer: str
    subject: str | None = None  # the traced node's handle: where the Map starts a line to an outside result
    evidence: list[dict]
    suggestions: list[FollowUp]


@dataclass(frozen=True)
class AskDeps:
    index_file: Callable[[], Path]
    sessions_dir: Callable[[], Path]
    write_json_atomic: Callable[[Path, dict], None]
    prune_sessions: Callable[[], None]


def lookup_request(req: AskRequest) -> lt.SearchRequest | lt.TraceRequest:
    """The lookup request that answers an Ask question."""
    if req.mode == "path":
        if not req.node_a or not req.node_b:
            raise HTTPException(status_code=422, detail="Path mode requires node_a and node_b.")
        return lt.TraceRequest(handle=req.node_a, to=req.node_b, budget=ASK_BUDGET)
    if req.mode == "explain":
        subject = (req.node_a or req.question).strip()
        if not subject:
            raise HTTPException(status_code=422, detail="Explain mode needs a node name.")
        return lt.TraceRequest(handle=subject, direction="both", budget=ASK_BUDGET)
    if not req.question.strip():
        raise HTTPException(status_code=422, detail="Ask a question.")
    return lt.SearchRequest(text=req.question.strip(), limit=30, budget=ASK_BUDGET)


def evidence_item(item: lq.Item) -> dict:
    """One answer line as an evidence row; `handle` is what the Map opens."""
    match = _HANDLE.match(item.handle)
    line = match["line"] if match else None
    return {
        "label": item.symbol or item.handle,
        "handle": item.handle,
        "repo": match["repo"] if match else "",
        "src": match["path"] if match else "",
        "loc": f"L{line}" if line else None,
        "kind": item.kind,
        "relation": item.relation,
        "direction": item.direction,
        "depth": item.depth,
    }


def answer_summary(answer: lq.Answer) -> str:
    """The answer's text without its item lines, which the evidence list shows."""
    lines = answer.text().splitlines()
    return "\n".join(lines[:2] + lines[2 + len(answer.items):])


def subject_handle(answer: lq.Answer) -> str | None:
    """The handle a trace started from, from its "subject: <handle>  <symbol>" note."""
    for note in answer.notes:
        if note.startswith("subject: "):
            return note[len("subject: "):].split("  ", 1)[0]
    return None


def follow_ups(mode: Mode, answer: lq.Answer) -> list[FollowUp]:
    """Offer to explain a few results: the candidates of an ambiguous name, the top matches or
    neighbours, or the steps between a path's two ends."""
    if answer.status not in ("ok", "ambiguous"):
        return []
    if answer.status == "ambiguous" or mode == "query":
        picked = answer.items[:3]
    elif mode == "explain":
        picked = answer.items[:2]
    else:
        picked = answer.items[1:-1][:2]
    return [
        FollowUp(label=f"Explain {item.symbol or item.handle}", mode="explain", node_a=item.handle)
        for item in picked
    ]


def answer_question(req: AskRequest, deps: AskDeps) -> AskResponse:
    request = lookup_request(req)
    answer = lt.run_query(request, deps.index_file())
    if answer.status == "not_indexed":
        reason = " ".join(answer.notes) or "The lookup index has not been built."
        raise HTTPException(status_code=503, detail={
            "code": "LOOKUP_INDEX_MISSING",
            "message": f"{reason} {INDEX_HINT}",
        })

    evidence = [evidence_item(item) for item in answer.items]
    suggestion_list = follow_ups(req.mode, answer)
    summary = answer_summary(answer)
    session_id = str(uuid.uuid4())
    deps.write_json_atomic(deps.sessions_dir() / f"{session_id}.json", {
        "session_id": session_id,
        "timestamp": datetime.now(tz=timezone.utc).isoformat(),
        "question": req.question,
        "mode": req.mode,
        "node_a": req.node_a,
        "node_b": req.node_b,
        "request": request.model_dump(),
        "status": answer.status,
        "answer_text": answer.text(),
        "evidence": evidence,
        "suggestions": [s.model_dump() for s in suggestion_list],
    })
    deps.prune_sessions()

    return AskResponse(
        session_id=session_id,
        question=req.question,
        mode_used=req.mode,
        status=answer.status,
        answer=summary,
        subject=subject_handle(answer),
        evidence=evidence,
        suggestions=suggestion_list,
    )


def create_ask_router(deps_factory: Callable[[], AskDeps]) -> tuple[APIRouter, Callable[[AskRequest], AskResponse]]:
    router = APIRouter()

    @router.post("/ask", response_model=AskResponse)
    def ask(req: AskRequest) -> AskResponse:
        return answer_question(req, deps_factory())

    return router, ask
