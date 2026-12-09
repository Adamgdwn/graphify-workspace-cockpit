"""The lookup tools as one contract shared by every surface.

The HTTP endpoint (``POST /api/graph/query``), the MCP server and the command
line all validate requests with these models and answer through
``run_query``, so the same question gets the same answer on each surface.
Limits are enforced here and rejected with a clear message rather than
silently clamped.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Annotated, Literal, Union, get_args

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from . import business_documents as documents
from . import findings as findings_store
from . import lookup_query as lq

_TEXT = 500  # longest text, handle or name accepted
_LIST = 50  # most files or relations accepted

TOOL_DESCRIPTIONS = {
    "search": (
        "Find symbols, files and document sections by name, path or concept words across the indexed "
        "repositories. Returns ranked repo:path:line handles; exact names come first. Use it to find "
        "where something is before opening files. kind business searches the owner's business documents "
        "instead: names and folders first, then matches in the text of documents on this computer, with a "
        "snippet; repo then names a document root."
    ),
    "trace": (
        "Follow links from one handle: what it calls or imports (direction out), what calls or imports "
        "it (in), or the shortest path to another handle (to). Handles: repo:path:line, repo:path, "
        "repo:path#symbol, or a bare name."
    ),
    "impact": (
        "List what depends on a symbol or on changed files, up to a few links away, plus references "
        "from other repositories that match a defined name (confidence NAME_MATCH)."
    ),
    "findings": (
        "Overlaps (identical files or document sections, copied code, near-duplicate documents, and "
        "documents with similar meaning when the scan used embeddings) or gaps "
        "(repositories failing a named check, such as missing tests or a stale graph), from the last "
        "findings scan. Each comes with a suggested action. Findings already in the baseline are hidden "
        "unless include_known is set."
    ),
}

# Graphify's file types plus the document node kinds. Code nodes carry no finer kind, so "function" or
# "class" is rejected with this list rather than answered as an empty search. "business" searches the
# names-only business document listing instead of the graphs.
SearchKind = Literal["code", "document", "heading", "page", "rationale", "concept", "paper", "image", "business"]
SEARCH_KINDS: tuple[str, ...] = get_args(SearchKind)

_BUDGET = Field(lq.DEFAULT_BUDGET, ge=lq.MIN_BUDGET, le=lq.MAX_BUDGET,
                description="Approximate token budget for the answer; items beyond it are cut and counted.")
_REPO = Field(None, max_length=_TEXT, description="Limit to one indexed repository, by name.")


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SearchRequest(_Request):
    tool: Literal["search"] = "search"
    text: str = Field(min_length=1, max_length=_TEXT, description="Name, path or concept words.")
    repo: str | None = _REPO
    kind: SearchKind | None = Field(
        None, description="Only this kind of node. code covers functions, classes and modules; there is no finer code "
                          "kind. business searches business documents by name instead.")
    limit: int = Field(20, ge=1, le=lq.MAX_SEARCH_LIMIT, description="Most results to return.")
    budget: int = _BUDGET


class TraceRequest(_Request):
    tool: Literal["trace"] = "trace"
    handle: str = Field(min_length=1, max_length=_TEXT, description="Where to start.")
    direction: Literal["out", "in", "both"] = Field("out", description="out: callees and imports; in: callers.")
    relations: list[Annotated[str, Field(max_length=40)]] | None = Field(
        None, max_length=_LIST,
        description="Only these relations (calls, imports, imports_from, references, contains, ...). "
                    "Default: all except containment and rationale.",
    )
    depth: int = Field(1, ge=1, le=lq.MAX_TRACE_DEPTH)
    to: str | None = Field(None, max_length=_TEXT, description="Find the shortest path to this handle instead.")
    repo: str | None = _REPO
    budget: int = _BUDGET


class ImpactRequest(_Request):
    tool: Literal["impact"] = "impact"
    handle: str | None = Field(None, max_length=_TEXT, description="The symbol or file whose dependents to list.")
    files: list[Annotated[str, Field(max_length=_TEXT)]] = Field(
        default_factory=list, max_length=_LIST,
        description="Changed files instead of a handle: repo:path, a path with repo, or an absolute path.",
    )
    repo: str | None = _REPO
    depth: int = Field(2, ge=1, le=lq.MAX_IMPACT_DEPTH)
    budget: int = _BUDGET

    @model_validator(mode="after")
    def _one_subject(self) -> ImpactRequest:
        if (self.handle is None) == (not self.files):
            raise ValueError("give either handle or files, not both or neither")
        return self


class FindingsRequest(_Request):
    tool: Literal["findings"] = "findings"
    kind: Literal["overlap", "gap"] = "overlap"
    repo: str | None = _REPO
    include_known: bool = Field(False, description="Also show findings already recorded in the baseline.")
    budget: int = _BUDGET


QueryRequest = Annotated[
    Union[SearchRequest, TraceRequest, ImpactRequest, FindingsRequest],
    Field(discriminator="tool"),
]
QUERY_REQUEST = TypeAdapter(QueryRequest)


def run_query(request: QueryRequest, index_file: Path) -> lq.Answer:
    """Answer one validated request from the index at ``index_file`` (opened read-only)."""
    if isinstance(request, SearchRequest) and request.kind == documents.KIND:
        return documents.search(documents.listing_path(index_file), request.text, root=request.repo,
                                limit=request.limit, budget=request.budget)
    conn = lq.open_index(index_file)
    try:
        if isinstance(request, SearchRequest):
            answer = lq.search(conn, request.text, repo=request.repo, kind=request.kind, limit=request.limit,
                               budget=request.budget)
            return _with_document_note(answer, request, index_file)
        if isinstance(request, TraceRequest):
            return lq.trace(conn, request.handle, direction=request.direction, relations=request.relations,
                            depth=request.depth, to=request.to, repo=request.repo, budget=request.budget)
        if isinstance(request, ImpactRequest):
            return lq.impact(conn, request.handle, files=request.files, repo=request.repo, depth=request.depth,
                             budget=request.budget)
        return lq.findings(conn, request.kind, repo=request.repo, budget=request.budget,
                           baseline=findings_store.load_baseline(findings_store.baseline_path(index_file)),
                           include_known=request.include_known)
    finally:
        if conn is not None:
            conn.close()


def _with_document_note(answer: lq.Answer, request: SearchRequest, index_file: Path) -> lq.Answer:
    """An unfiltered search says how many business documents match, so agents learn they exist."""
    if request.kind is not None or request.repo is not None:
        return answer
    count = documents.count_matches(documents.listing_path(index_file), request.text)
    if not count:
        return answer
    note = (f"{count}{'+' if count == documents.FETCH_CAP else ''} business document"
            f"{'' if count == 1 else 's'} also match by name; search again with kind business")
    return replace(answer, notes=(*answer.notes, note))


def answer_payload(answer: lq.Answer) -> dict:
    """The JSON form: every field of the answer plus its text."""
    return {**answer.as_dict(), "text": answer.text()}
