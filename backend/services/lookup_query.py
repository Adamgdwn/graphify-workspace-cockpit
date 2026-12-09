"""Read-only queries over the lookup index: search, trace, impact and findings.

Every query returns an ``Answer`` with:

- handles in the form ``repo:path:line``, each with the relation and the
  confidence that tie it to the question;
- a status that separates ``not_indexed`` (the index has no data for this, so
  an empty answer means nothing) from ``nothing_found`` (the index covers it
  and the answer is empty), plus ``ambiguous`` when a name matches several
  symbols;
- one freshness line per repository (or a summary when there are many);
- a token budget (default about 1,000). When items are cut to fit, the answer
  says so.

The index is opened read-only. Source files are never read; the only file
system checks are whether a path exists and the repository's git HEAD.
"""

from __future__ import annotations

import re
import sqlite3
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Iterable, Iterator, Literal, Sequence

from .lookup_index import SCHEMA_VERSION, label_words

Status = Literal["ok", "nothing_found", "not_indexed", "ambiguous"]
Direction = Literal["out", "in", "both"]
FindingKind = Literal["overlap", "gap"]

DEFAULT_BUDGET = 1000
MIN_BUDGET = 200
MAX_BUDGET = 8000
MAX_TRACE_DEPTH = 3
MAX_IMPACT_DEPTH = 4
MAX_PATH_HOPS = 6
MAX_SEARCH_LIMIT = 100

# Relations that place one node inside another: structure, not dependency.
STRUCTURAL_RELATIONS = ("contains", "method")
# Relations a trace or impact leaves out unless the caller names them.
DEFAULT_EXCLUDED_RELATIONS = (*STRUCTURAL_RELATIONS, "rationale_for")

_FETCH_CAP = 200  # most search candidates ranked
_VISIT_CAP = 5000  # most nodes one walk visits
_BATCH = 500  # most ids in one SQL IN list
_SYMBOL_WIDTH = 80
_FRESHNESS_DETAIL = 3  # repositories listed one per line before summarising


# ------------------------------------------------------------------ answers


@dataclass(frozen=True)
class Item:
    """One line of an answer: a handle and how it relates to the question."""

    handle: str
    symbol: str = ""
    kind: str | None = None
    relation: str | None = None
    direction: str | None = None  # "out": subject -> item; "in": item -> subject
    confidence: str | None = None
    score: float | None = None
    depth: int | None = None
    note: str | None = None

    def text(self) -> str:
        parts: list[str] = []
        if self.relation:
            parts.append(f"<-{self.relation}-" if self.direction == "in" else f"-{self.relation}->")
        parts.append(self.handle)
        if self.symbol:
            parts.append(_clip(self.symbol))
        tags = [tag for tag in (self.kind, self._confidence_text()) if tag]
        if self.depth and self.depth > 1:
            tags.append(f"depth {self.depth}")
        if tags:
            parts.append(f"[{', '.join(tags)}]")
        if self.note:
            parts.append(f"({self.note})")
        return "  ".join(parts)

    def _confidence_text(self) -> str | None:
        if self.confidence and self.score is not None and self.score < 1:
            return f"{self.confidence} {self.score:.2f}"
        return self.confidence


@dataclass(frozen=True)
class Answer:
    tool: str
    query: str
    status: Status
    items: tuple[Item, ...] = ()
    total: int = 0
    truncated: bool = False
    freshness: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()
    budget: int = DEFAULT_BUDGET

    def text(self) -> str:
        lines = [f"{self.tool}: {self.query}", f"status: {self._status_text()}"]
        lines += [item.text() for item in self.items]
        lines += [f"note: {note}" for note in self.notes]
        lines += [f"freshness: {line}" for line in self.freshness]
        return "\n".join(lines)

    def as_dict(self) -> dict:
        data = asdict(self)
        data["tokens"] = estimate_tokens(self.text())
        return data

    def _status_text(self) -> str:
        if self.status == "ok":
            text = f"ok, {self.total} result{'' if self.total == 1 else 's'}"
        elif self.status == "ambiguous":
            text = f"ambiguous, {self.total} candidates; repeat with one handle"
        elif self.status == "nothing_found":
            text = "nothing found (the index covers this; the answer is empty)"
        else:
            text = "not indexed (the index has no data for this; an empty answer means nothing)"
        if self.truncated:
            text += f"; showing {len(self.items)}, cut to fit {self.budget} tokens"
        return text


def estimate_tokens(text: str) -> int:
    """Rough token count (four characters per token)."""
    return (len(text) + 3) // 4


# ------------------------------------------------------------------ opening


def open_index(db_path: Path) -> sqlite3.Connection | None:
    """Open the index read-only, or return None when it has not been built."""
    if not db_path.is_file():
        return None
    return sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)


# -------------------------------------------------------------------- tools


def search(
    conn: sqlite3.Connection | None,
    text: str,
    *,
    repo: str | None = None,
    kind: str | None = None,
    limit: int = 20,
    budget: int = DEFAULT_BUDGET,
) -> Answer:
    """Rank symbols, files and documents by name, path or concept words.

    Exact name or path matches come first, then full-text matches that contain
    every word; when none do, matches with any word.
    """
    query = _describe(f'"{text}"', repo=repo, kind=kind)
    scope = _scope(conn, "search", query, repo, budget)
    if isinstance(scope, Answer):
        return scope
    assert conn is not None
    limit = max(1, min(limit, MAX_SEARCH_LIMIT))
    ids = _exact_matches(conn, text.strip(), scope, kind)
    fts_ids, loose = _fts_matches(conn, label_words(text), scope, kind)
    ids += [node_id for node_id in fts_ids if node_id not in ids]
    ids = ids[:_FETCH_CAP]
    nodes = _nodes_by_id(conn, ids[:limit])
    items = [_item(nodes[node_id]) for node_id in ids[:limit]]
    notes = []
    if loose:
        notes.append("no result has every word; these have at least one")
    if len(ids) > limit:
        notes.append(f"{len(ids)}{'+' if len(ids) == _FETCH_CAP else ''} matches; raise the limit for more")
    repo_ids = {node.repo_id for node in nodes.values()} or _scope_repo_ids(conn, scope)
    status: Status = "ok" if items else "nothing_found"
    return _finish(conn, "search", query, status, items, repo_ids, notes, budget, total=len(items))


def trace(
    conn: sqlite3.Connection | None,
    ref: str,
    *,
    direction: Direction = "out",
    relations: Sequence[str] | None = None,
    depth: int = 1,
    to: str | None = None,
    repo: str | None = None,
    budget: int = DEFAULT_BUDGET,
) -> Answer:
    """Follow links from one handle: callees and imports (``out``), callers and
    importers (``in``), or the shortest path to another handle (``to``).

    Containment and rationale links are left out unless named in ``relations``.
    """
    if direction not in ("out", "in", "both"):
        raise ValueError(f"direction must be out, in or both, not {direction!r}")
    depth = max(1, min(depth, MAX_TRACE_DEPTH))
    query = _describe(f'"{ref}"', to=to, direction=None if to else direction, depth=None if to else depth,
                      relations=",".join(relations) if relations else None, repo=repo)
    scope = _scope(conn, "trace", query, repo, budget)
    if isinstance(scope, Answer):
        return scope
    assert conn is not None
    start = _resolve(conn, ref, repo)
    if start.status != "ok":
        return _from_resolution(conn, "trace", query, start, budget)
    subject = start.nodes[0]
    if to is not None:
        return _trace_path(conn, query, subject, to, relations, budget)

    steps = _walk(conn, [subject.node_id], direction, relations, depth)
    nodes = _nodes_by_id(conn, [step.node_id for step in steps] + [subject.node_id])
    items = [_step_item(step, nodes, "via", always=False) for step in steps]
    items += _unresolved_items(conn, subject.node_id, direction, relations)
    notes = [f"subject: {subject.handle}  {_clip(subject.symbol)}", *_resolution_notes(start)]
    if not relations:
        notes.append("containment and rationale links left out; name them in relations to include them")
    status: Status = "ok" if items else "nothing_found"
    repo_ids = {subject.repo_id}
    return _finish(conn, "trace", query, status, items, repo_ids, notes, budget)


def impact(
    conn: sqlite3.Connection | None,
    ref: str | None = None,
    *,
    files: Sequence[str] = (),
    repo: str | None = None,
    depth: int = 2,
    budget: int = DEFAULT_BUDGET,
) -> Answer:
    """What depends on a symbol, or on changed files, up to ``depth`` links away.

    Items found by following links in the index come first. Then come
    references in other repositories to a name this code defines; those are
    matched by name only and carry the confidence ``NAME_MATCH``.
    """
    if (ref is None) == (not files):
        raise ValueError("pass either a handle or files")
    depth = max(1, min(depth, MAX_IMPACT_DEPTH))
    query = _describe(f'"{ref}"' if ref is not None else f"files={','.join(files)}", repo=repo, depth=depth)
    scope = _scope(conn, "impact", query, repo, budget)
    if isinstance(scope, Answer):
        return scope
    assert conn is not None
    if ref is not None:
        start = _resolve(conn, ref, repo)
        if start.status != "ok":
            return _from_resolution(conn, "impact", query, start, budget)
        seeds = _with_contents(conn, start.nodes[0])
        notes = [f"subject: {seeds[0].handle}  {_clip(seeds[0].symbol)}", *_resolution_notes(start)]
    else:
        seeds, notes, missing_status = _file_seeds(conn, files, repo)
        if not seeds:
            return _finish(conn, "impact", query, missing_status, [], _scope_repo_ids(conn, scope), notes, budget)

    seed_ids = {seed.node_id for seed in seeds}
    steps = _walk(conn, seed_ids, "in", None, depth)
    nodes = _nodes_by_id(conn, [step.node_id for step in steps] + list(seed_ids))
    items = [_step_item(step, nodes, "on", always=len(seed_ids) > 1) for step in steps]
    name_items = _name_matches(conn, seeds)
    dependent_files = {(nodes[step.node_id].repo_id, nodes[step.node_id].path) for step in steps}
    notes.append(f"{len(steps)} dependents in {len(dependent_files)} files; "
                 f"{len(name_items)} possible references from other repositories by name")
    repo_ids = {seed.repo_id for seed in seeds} | {node.repo_id for node in nodes.values()}
    status: Status = "ok" if items or name_items else "nothing_found"
    return _finish(conn, "impact", query, status, items + name_items, repo_ids, notes, budget)


@dataclass(frozen=True)
class Baseline:
    """Finding fingerprints recorded as known, and when they were recorded."""

    fingerprints: frozenset[str]
    recorded_at: str


def findings(
    conn: sqlite3.Connection | None,
    kind: FindingKind = "overlap",
    *,
    repo: str | None = None,
    budget: int = DEFAULT_BUDGET,
    baseline: Baseline | None = None,
    include_known: bool = False,
) -> Answer:
    """Overlaps or gaps stored by the last findings scan (``backend.services.findings``).

    ``overlap``: identical files, identical document sections, code clones and
    near-duplicate documents, strongest method first.
    ``gap``: one line per repository with failed checks.
    Findings in the baseline are left out unless ``include_known`` is set.
    """
    if kind not in ("overlap", "gap"):
        raise ValueError(f"kind must be overlap or gap, not {kind!r}")
    query = _describe(kind, repo=repo, include_known=include_known or None)
    scope = _scope(conn, "findings", query, repo, budget)
    if isinstance(scope, Answer):
        return scope
    assert conn is not None
    scan = dict(conn.execute("SELECT key, value FROM findings_scan").fetchall())
    if not scan:
        return _not_indexed("findings", query, "no findings scan has run; run: python -m backend.lookup index scan",
                            budget)
    stored = _stored_findings(conn, kind, repo)
    shown = stored
    if baseline is not None and not include_known:
        shown = [f for f in stored if f.fingerprint not in baseline.fingerprints]
    items = _overlap_items(shown) if kind == "overlap" else _gap_items(conn, shown, repo)
    notes = _findings_notes(scan, baseline, len(stored) - len(shown))
    status: Status = "ok" if items else "nothing_found"
    return _finish(conn, "findings", query, status, items, _scope_repo_ids(conn, scope), notes, budget)


def location_handle(repo: str, path: str, start: int | None = None, end: int | None = None) -> str:
    """``repo:path:start-end``, shortened when parts are missing or equal."""
    base = f"{repo}:{path}" if path else repo
    if start is None:
        return base
    return f"{base}:{start}" if end in (None, start) else f"{base}:{start}-{end}"


def repo_problems(conn: sqlite3.Connection) -> dict[str, tuple[str, ...]]:
    """Each indexed repository's freshness problems (empty when current)."""
    ids = [row[0] for row in conn.execute("SELECT repo_id FROM repos")]
    return {state.name: state.problems for state in _repo_states(conn, ids)}


def stored_finding(conn: sqlite3.Connection | None, fingerprint: str) -> dict | None:
    """One stored finding by fingerprint, shaped as in ``findings_report`` (``known`` is False), or None."""
    if conn is None or _index_problem(conn):
        return None
    row = conn.execute("SELECT kind FROM findings WHERE fingerprint = ?", (fingerprint,)).fetchone()
    if row is None:
        return None
    found = [f for f in _stored_findings(conn, row[0], None) if f.fingerprint == fingerprint]
    return {"kind": row[0], **found[0].as_dict(False)}


def findings_report(conn: sqlite3.Connection | None, *, baseline: Baseline | None = None) -> dict:
    """Every stored finding with its locations, and the repository-by-check matrix, for the cockpit.

    Unlike ``findings`` it is not cut to a token budget and hides nothing: each
    finding carries ``known`` (in the baseline) so the page can filter.
    Overlaps use the same ranking as ``findings``. Folder copies from the copy
    scan are listed apart, as ``working_copies``: their locations are folders,
    not files in indexed repositories.
    """
    problem = _index_problem(conn)
    scan: dict[str, str] = {}
    if problem is None:
        assert conn is not None
        scan = dict(conn.execute("SELECT key, value FROM findings_scan").fetchall())
        if not scan:
            problem = "no findings scan has run; run: python -m backend.lookup index scan"
    if problem is not None:
        return {"status": "not_indexed", "reason": problem}
    assert conn is not None
    known = baseline.fingerprints if baseline else frozenset()
    checks: dict[str, dict[str, str]] = defaultdict(dict)
    for repo, name, status in conn.execute("SELECT repo, check_name, status FROM finding_checks ORDER BY repo"):
        checks[repo][name] = status
    gaps = sorted(_stored_findings(conn, "gap", None), key=lambda f: f.fingerprint)
    overlaps = _ranked_overlaps(_stored_findings(conn, "overlap", None))
    return {
        "status": "ok",
        "reason": None,
        "scan": scan,
        "baseline_recorded_at": baseline.recorded_at if baseline else None,
        "overlaps": [f.as_dict(f.fingerprint in known) for f in overlaps if f.method != "folder_copy"],
        "working_copies": [f.as_dict(f.fingerprint in known) for f in overlaps if f.method == "folder_copy"],
        "gaps": [f.as_dict(f.fingerprint in known) for f in gaps],
        "checks": dict(checks),
        "repo_problems": {name: list(found) for name, found in repo_problems(conn).items()},
    }


# --------------------------------------------------------------- assembling


def _finish(
    conn: sqlite3.Connection,
    tool: str,
    query: str,
    status: Status,
    items: Sequence[Item],
    repo_ids: Iterable[int],
    notes: Sequence[str],
    budget: int,
    *,
    total: int | None = None,
) -> Answer:
    """Attach freshness and cut the items to fit the budget."""
    total = len(items) if total is None else total
    answer = Answer(tool, query, status, (), total, False, _freshness(conn, repo_ids), tuple(notes),
                    clamp_budget(budget))
    return fit(answer, items)


def clamp_budget(budget: int) -> int:
    return max(MIN_BUDGET, min(budget, MAX_BUDGET))


def fit(answer: Answer, items: Sequence[Item]) -> Answer:
    """Keep the items that fit the answer's token budget; the answer says when some were cut."""
    room = answer.budget * 4 - len(replace(answer, truncated=True).text())
    kept: list[Item] = []
    for item in items:
        room -= len(item.text()) + 1
        if room < 0:
            break
        kept.append(item)
    return replace(answer, items=tuple(kept), truncated=len(kept) < len(items))


def _not_indexed(tool: str, query: str, reason: str, budget: int) -> Answer:
    return Answer(tool, query, "not_indexed", notes=(reason,), budget=max(MIN_BUDGET, min(budget, MAX_BUDGET)))


def _scope(conn: sqlite3.Connection | None, tool: str, query: str, repo: str | None, budget: int) -> int | None | Answer:
    """Check the index is usable and resolve the repository filter.

    Returns the repository id (None for all repositories) or a not-indexed answer.
    """
    problem = _index_problem(conn)
    if problem:
        return _not_indexed(tool, query, problem, budget)
    assert conn is not None
    if repo is None:
        return None
    repo_id = _repo_id(conn, repo)
    if repo_id is None:
        return _not_indexed(tool, query, f"repository {repo!r} is not in the index", budget)
    return repo_id


def _index_problem(conn: sqlite3.Connection | None) -> str | None:
    if conn is None:
        return "no lookup index has been built"
    try:
        row = conn.execute("SELECT value FROM schema_info WHERE key = 'schema_version'").fetchone()
        repo_count = conn.execute("SELECT count(*) FROM repos").fetchone()[0]
    except sqlite3.DatabaseError:
        return "the lookup index cannot be read; rebuild it"
    if row is None or row[0] != str(SCHEMA_VERSION):
        return f"the lookup index uses schema {row[0] if row else 'unknown'}, not {SCHEMA_VERSION}; rebuild it"
    if repo_count == 0:
        return "the lookup index holds no repositories"
    return None


def _describe(subject: str, **options: object) -> str:
    extras = " ".join(f"{key}={value}" for key, value in options.items() if value is not None)
    return f"{subject} {extras}".strip()


def _clip(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= _SYMBOL_WIDTH else text[: _SYMBOL_WIDTH - 1] + "…"


# -------------------------------------------------------------------- nodes


@dataclass(frozen=True)
class _Node:
    node_id: int
    repo_id: int
    repo: str
    uid: str
    symbol: str
    path: str
    line: int | None
    file_type: str | None
    node_kind: str | None

    @property
    def handle(self) -> str:
        return f"{self.repo}:{self.path}:{self.line}" if self.line else f"{self.repo}:{self.path}"

    @property
    def kind(self) -> str | None:
        return self.node_kind or self.file_type

    @property
    def is_file(self) -> bool:
        return self.symbol == PurePosixPath(self.path).name


_NODE_SELECT = (
    "SELECT n.node_id, n.repo_id, r.name, n.uid, n.symbol, n.path, n.line, n.file_type, n.node_kind "
    "FROM nodes n JOIN repos r ON r.repo_id = n.repo_id WHERE "
)
_NOT_RATIONALE = "coalesce(n.file_type, '') <> 'rationale'"


def _nodes(conn: sqlite3.Connection, where: str, params: Sequence[object] = ()) -> list[_Node]:
    return [_Node(*row) for row in conn.execute(_NODE_SELECT + where, tuple(params))]


def _nodes_by_id(conn: sqlite3.Connection, ids: Iterable[int]) -> dict[int, _Node]:
    found: dict[int, _Node] = {}
    for batch in _batches(list(dict.fromkeys(ids))):
        for node in _nodes(conn, f"n.node_id IN ({_marks(batch)})", batch):
            found[node.node_id] = node
    return found


def _item(node: _Node, **fields: object) -> Item:
    return Item(handle=node.handle, symbol=node.symbol, kind=node.kind, **fields)  # type: ignore[arg-type]


def _repo_id(conn: sqlite3.Connection, name: str) -> int | None:
    row = conn.execute("SELECT repo_id FROM repos WHERE name = ?", (name,)).fetchone()
    return int(row[0]) if row else None


def _scope_repo_ids(conn: sqlite3.Connection, repo_id: int | None) -> list[int]:
    if repo_id is not None:
        return [repo_id]
    return [row[0] for row in conn.execute("SELECT repo_id FROM repos")]


def _batches(values: Sequence) -> Iterator[list]:
    for start in range(0, len(values), _BATCH):
        yield list(values[start : start + _BATCH])


def _marks(values: Sequence) -> str:
    return ", ".join("?" * len(values))


# ------------------------------------------------------------------- search


def _exact_matches(conn: sqlite3.Connection, text: str, repo_id: int | None, kind: str | None) -> list[int]:
    """Nodes named exactly ``text`` (with or without ``()``), or the file at that path."""
    if not text:
        return []
    path = _normalize_path(text)
    suffix = "%/" + path.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    where = (
        "(n.symbol = ? OR n.label = ? OR n.label = ? "
        "OR ((n.path = ? OR n.path LIKE ? ESCAPE '\\') AND n.label = ?))"
    )
    params: list[object] = [text, text, f"{text}()", path, suffix, PurePosixPath(path).name]
    where, params = _with_filters(where, params, repo_id, kind)
    return [node.node_id for node in _nodes(conn, where + " ORDER BY r.name, n.path, n.line", params)]


def _fts_matches(
    conn: sqlite3.Connection, words: list[str], repo_id: int | None, kind: str | None
) -> tuple[list[int], bool]:
    """Full-text matches with every word; failing that, with any word."""
    if not words:
        return [], False
    terms = [f'"{word}"' for word in dict.fromkeys(words)]
    attempts = [(" ".join(terms), False)] + ([(" OR ".join(terms), True)] if len(terms) > 1 else [])
    where, params = _with_filters("node_fts MATCH ?", [], repo_id, kind)
    sql = (
        "SELECT n.node_id FROM node_fts JOIN nodes n ON n.node_id = node_fts.rowid "
        f"JOIN repos r ON r.repo_id = n.repo_id WHERE {where} "
        "ORDER BY bm25(node_fts, 8.0, 1.0, 4.0), n.node_id LIMIT ?"
    )
    for expression, loose in attempts:
        ids = [row[0] for row in conn.execute(sql, (expression, *params, _FETCH_CAP))]
        if ids:
            return ids, loose
    return [], False


def _with_filters(
    where: str, params: list[object], repo_id: int | None, kind: str | None
) -> tuple[str, list[object]]:
    if repo_id is not None:
        where += " AND n.repo_id = ?"
        params.append(repo_id)
    if kind:
        where += " AND (n.file_type = ? OR n.node_kind = ?)"
        params += [kind, kind]
    return where, params


# --------------------------------------------------------------- resolution


@dataclass(frozen=True)
class _Resolution:
    status: Status
    nodes: tuple[_Node, ...] = ()
    reason: str = ""
    repo_ids: tuple[int, ...] = ()


_HANDLE_SHAPE = re.compile(r"[^:]+:[^:]*[/#.][^:]*(:\d+)?")


def _resolve(conn: sqlite3.Connection, ref: str, repo: str | None) -> _Resolution:
    """Turn a handle, a uid or a name into one node.

    Accepted forms: ``repo:path:line``, ``repo:path`` (the file),
    ``repo:path#symbol`` (a uid), or a bare symbol name (``run_query`` matches
    ``run_query()``), optionally limited by ``repo``.
    """
    ref = ref.strip()
    if not ref:
        return _Resolution("nothing_found", reason="empty handle")
    repo_name, rest = _split_repo(conn, ref)
    if repo_name:
        return _resolve_in_repo(conn, repo_name, rest)
    if _HANDLE_SHAPE.fullmatch(ref):
        return _Resolution("not_indexed", reason=f"repository {ref.split(':', 1)[0]!r} is not in the index")
    return _resolve_name(conn, ref, repo)


def _split_repo(conn: sqlite3.Connection, text: str) -> tuple[str | None, str]:
    head, sep, rest = text.partition(":")
    if sep and _repo_id(conn, head) is not None:
        return head, rest
    return None, text


def _resolve_in_repo(conn: sqlite3.Connection, repo: str, rest: str) -> _Resolution:
    repo_id = _repo_id(conn, repo)
    assert repo_id is not None
    if "#" in rest:
        path, _, symbol = rest.partition("#")
        nodes = _nodes(conn, "n.uid = ?", (f"{repo}:{_normalize_path(path)}#{symbol}",))
        if nodes:
            return _Resolution("ok", tuple(nodes))
        if not _nodes(conn, "n.repo_id = ? AND n.path = ? LIMIT 1", (repo_id, _normalize_path(path))):
            return _missing_path(conn, repo, _normalize_path(path))
        return _Resolution("nothing_found", reason=f"no symbol {symbol!r} in {repo}:{path}", repo_ids=(repo_id,))
    match = re.fullmatch(r"(.+):(\d+)", rest)
    path = _normalize_path(match.group(1) if match else rest)
    nodes = _nodes(conn, "n.repo_id = ? AND n.path = ? ORDER BY n.line", (repo_id, path))
    if not nodes:
        return _missing_path(conn, repo, path)
    return _pick_at_line(nodes, int(match.group(2)) if match else None)


def _pick_at_line(nodes: list[_Node], line: int | None) -> _Resolution:
    """Choose the node a ``path:line`` handle means; the file when no line is given."""
    if line is None:
        return _Resolution("ok", tuple([node for node in nodes if node.is_file][:1] or nodes[:1]))
    candidates, reason = _nodes_at_line(nodes, line)
    if len(candidates) > 1:  # a file and its first heading can share line 1: prefer the file
        candidates = [node for node in candidates if node.is_file] or candidates
    if len(candidates) == 1:
        return _Resolution("ok", (candidates[0],), reason)
    return _Resolution("ambiguous", tuple(candidates), f"{len(candidates)} symbols start at line {line}")


def _nodes_at_line(nodes: list[_Node], line: int) -> tuple[list[_Node], str]:
    """Symbols starting at ``line``, else the nearest symbol above it. Docstrings
    (rationale nodes) count only when nothing else starts at that line."""
    symbols = [node for node in nodes if node.file_type != "rationale"]
    at_line = [node for node in symbols if node.line == line] or [node for node in nodes if node.line == line]
    if at_line:
        return at_line, ""
    above = [node for node in symbols if (node.line or 0) < line]
    if not above:
        return nodes[:1], f"nothing starts at or above line {line}; using the start of the file"
    nearest = max(node.line or 0 for node in above)
    return [node for node in above if (node.line or 0) == nearest], (
        f"nothing starts at line {line}; using the nearest symbol above it"
    )


def _resolve_name(conn: sqlite3.Connection, name: str, repo: str | None) -> _Resolution:
    params: list[object] = [name, name, f"{name}()"]
    where = f"(n.symbol = ? {{c}} OR n.label = ? {{c}} OR n.label = ? {{c}}) AND {_NOT_RATIONALE}"
    if repo is not None:
        where += " AND r.name = ?"
        params.append(repo)
    nodes: list[_Node] = []
    for collation in ("", "COLLATE NOCASE"):
        nodes = _nodes(conn, where.format(c=collation) + " ORDER BY r.name, n.path, n.line", params)
        if nodes:
            break
    if len(nodes) == 1:
        return _Resolution("ok", (nodes[0],))
    if nodes:
        return _Resolution("ambiguous", tuple(nodes), f"{len(nodes)} symbols are named {name!r}")
    where_text = f"in {repo}" if repo else "in any indexed repository"
    repo_ids = tuple(_scope_repo_ids(conn, _repo_id(conn, repo) if repo else None))
    return _Resolution("nothing_found", reason=f"no symbol named {name!r} {where_text}", repo_ids=repo_ids)


def _missing_path(conn: sqlite3.Connection, repo: str | None, path: str) -> _Resolution:
    """Not in the index: say whether the file exists (not indexed) or not (nothing found)."""
    rows = conn.execute(
        "SELECT repo_id, name, root FROM repos" + (" WHERE name = ?" if repo else ""), (repo,) if repo else ()
    ).fetchall()
    for repo_id, name, root in rows:
        if _exists_inside(Path(root), path):
            return _Resolution(
                "not_indexed",
                reason=f"{name}:{path} exists but is not in the graph; rebuild the graph and the index",
                repo_ids=(repo_id,),
            )
    where_text = f"in {repo}" if repo else "in any indexed repository"
    return _Resolution("nothing_found", reason=f"no file {path!r} {where_text}", repo_ids=tuple(r[0] for r in rows))


def _exists_inside(root: Path, path: str) -> bool:
    try:
        candidate = (root / path).resolve()
        return candidate.is_relative_to(root.resolve()) and candidate.exists()
    except (OSError, ValueError):
        return False


def _normalize_path(path: str) -> str:
    path = path.strip().replace("\\", "/")
    while path.startswith("./"):
        path = path[2:]
    return path.rstrip("/")


def _from_resolution(conn: sqlite3.Connection, tool: str, query: str, res: _Resolution, budget: int) -> Answer:
    items = [_item(node, note=node.uid) for node in res.nodes] if res.status == "ambiguous" else []
    repo_ids = {node.repo_id for node in res.nodes} or set(res.repo_ids)
    return _finish(conn, tool, query, res.status, items, repo_ids, [res.reason] if res.reason else [], budget)


def _resolution_notes(res: _Resolution) -> list[str]:
    return [res.reason] if res.reason else []


# -------------------------------------------------------------------- walks


@dataclass(frozen=True)
class _Step:
    node_id: int
    via: int
    relation: str
    direction: str
    confidence: str | None
    score: float | None
    depth: int


def _edges(
    conn: sqlite3.Connection, frontier: Sequence[int], directions: Sequence[str], relations: Sequence[str] | None
) -> Iterator[tuple[int, int, str, str, str | None, float | None]]:
    """Links touching the frontier: (near node, far node, relation, direction, confidence, score)."""
    chosen = tuple(relations) if relations else DEFAULT_EXCLUDED_RELATIONS
    relation_sql = f"l.relation {'IN' if relations else 'NOT IN'} ({_marks(chosen)})"
    for direction in directions:
        near, far = ("src", "dst") if direction == "out" else ("dst", "src")
        for batch in _batches(frontier):
            sql = (
                f"SELECT l.{near}, l.{far}, l.relation, l.confidence, l.score FROM links l "
                f"WHERE l.{near} IN ({_marks(batch)}) AND {relation_sql} "
                f"ORDER BY coalesce(l.confidence, '') <> 'EXTRACTED', l.relation, l.{far}"
            )
            for near_id, far_id, relation, confidence, score in conn.execute(sql, (*batch, *chosen)):
                yield near_id, far_id, relation, direction, confidence, score


def _walk(
    conn: sqlite3.Connection,
    seeds: Iterable[int],
    direction: Direction,
    relations: Sequence[str] | None,
    depth: int,
) -> list[_Step]:
    """Breadth-first walk; each node is reported once, at its shortest depth."""
    directions = ("out", "in") if direction == "both" else (direction,)
    frontier = list(dict.fromkeys(seeds))
    seen = set(frontier)
    steps: list[_Step] = []
    for level in range(1, depth + 1):
        next_frontier: list[int] = []
        for near, far, relation, step_direction, confidence, score in _edges(conn, frontier, directions, relations):
            if far in seen or len(seen) >= _VISIT_CAP:
                continue
            seen.add(far)
            next_frontier.append(far)
            steps.append(_Step(far, near, relation, step_direction, confidence, score, level))
        frontier = next_frontier
        if not frontier:
            break
    return steps


def _step_item(step: _Step, nodes: dict[int, _Node], prefix: str, *, always: bool) -> Item:
    """Item for a walk step; the note names the node it was reached from when that is not obvious."""
    note = f"{prefix} {_clip(nodes[step.via].symbol)}" if always or step.depth > 1 else None
    return _item(
        nodes[step.node_id],
        relation=step.relation,
        direction=step.direction,
        confidence=step.confidence,
        score=step.score,
        depth=step.depth,
        note=note,
    )


def _unresolved_items(
    conn: sqlite3.Connection, node_id: int, direction: Direction, relations: Sequence[str] | None
) -> list[Item]:
    """References from the subject to names no indexed file defines."""
    directions = ("out", "in") if direction == "both" else (direction,)
    chosen = tuple(relations) if relations else DEFAULT_EXCLUDED_RELATIONS
    rows = conn.execute(
        f"SELECT name, external, relation, direction FROM unresolved WHERE node_id = ? "
        f"AND direction IN ({_marks(directions)}) AND relation {'IN' if relations else 'NOT IN'} ({_marks(chosen)}) "
        "ORDER BY relation, name",
        (node_id, *directions, *chosen),
    ).fetchall()
    return [
        Item(handle=name, kind="external, not indexed" if external else "not indexed", relation=relation,
             direction=row_direction)
        for name, external, relation, row_direction in rows
    ]


# --------------------------------------------------------------------- path


def _trace_path(
    conn: sqlite3.Connection, query: str, start: _Node, to: str, relations: Sequence[str] | None, budget: int
) -> Answer:
    target = _resolve(conn, to, start.repo)
    if target.status != "ok":
        res = replace(target, reason=f"target: {target.reason}" if target.reason else "")
        return _from_resolution(conn, "trace", query, res, budget)
    end = target.nodes[0]
    repo_ids = {start.repo_id, end.repo_id}
    if end.repo_id != start.repo_id:
        note = "links do not cross repositories yet; trace each side in its own repository"
        return _finish(conn, "trace", query, "nothing_found", [], repo_ids, [note], budget)
    steps, directed = _shortest_path(conn, start.node_id, end.node_id, relations)
    if steps is None:
        note = f"no path within {MAX_PATH_HOPS} links"
        return _finish(conn, "trace", query, "nothing_found", [], repo_ids, [note], budget)
    nodes = _nodes_by_id(conn, [start.node_id] + [step.node_id for step in steps])
    items = [_item(start, depth=0)] + [_item(nodes[s.node_id], relation=s.relation, direction=s.direction,
                                             confidence=s.confidence, score=s.score) for s in steps]
    notes = [] if directed else ["no path follows links forwards only; this one also follows them backwards"]
    return _finish(conn, "trace", query, "ok", items, repo_ids, notes, budget)


def _shortest_path(
    conn: sqlite3.Connection, start: int, end: int, relations: Sequence[str] | None
) -> tuple[list[_Step] | None, bool]:
    """Shortest path following links forwards; failing that, in either direction."""
    if start == end:
        return [], True
    for directions in (("out",), ("out", "in")):
        parents = _search_parents(conn, start, end, directions, relations)
        if parents is not None:
            path = [parents[end]]
            while path[-1].via != start:
                path.append(parents[path[-1].via])
            return path[::-1], len(directions) == 1
    return None, False


def _search_parents(
    conn: sqlite3.Connection, start: int, end: int, directions: Sequence[str], relations: Sequence[str] | None
) -> dict[int, _Step] | None:
    parents: dict[int, _Step] = {}
    frontier = [start]
    for level in range(1, MAX_PATH_HOPS + 1):
        next_frontier: list[int] = []
        for near, far, relation, direction, confidence, score in _edges(conn, frontier, directions, relations):
            if far == start or far in parents:
                continue
            parents[far] = _Step(far, near, relation, direction, confidence, score, level)
            if far == end:
                return parents
            next_frontier.append(far)
        if not next_frontier or len(parents) >= _VISIT_CAP:
            return None
        frontier = next_frontier
    return None


# ------------------------------------------------------------------- impact


def _with_contents(conn: sqlite3.Connection, node: _Node) -> list[_Node]:
    """The node plus everything it contains in the same file (a class's methods, a file's symbols)."""
    steps = _walk(conn, [node.node_id], "out", STRUCTURAL_RELATIONS, MAX_TRACE_DEPTH + 2)
    contents = _nodes_by_id(conn, [step.node_id for step in steps])
    return [node] + [child for child in contents.values() if child.path == node.path]


def _file_seeds(
    conn: sqlite3.Connection, files: Sequence[str], repo: str | None
) -> tuple[list[_Node], list[str], Status]:
    """Every node in the given files; notes and a status for files not in the index."""
    seeds: list[_Node] = []
    notes: list[str] = []
    statuses: set[Status] = set()
    for spec in files:
        repo_name, path = _split_file(conn, spec, repo)
        where, params = "n.path = ?", [path]
        if repo_name:
            where, params = where + " AND r.name = ?", params + [repo_name]
        found = _nodes(conn, where, params)
        if found:
            seeds += found
            continue
        missing = _missing_path(conn, repo_name, path)
        notes.append(missing.reason)
        statuses.add(missing.status)
    if seeds:
        file_count = len({(seed.repo_id, seed.path) for seed in seeds})
        notes.insert(0, f"subject: {len(seeds)} symbols in {file_count} files")
    return seeds, notes, "not_indexed" if "not_indexed" in statuses else "nothing_found"


def _split_file(conn: sqlite3.Connection, spec: str, repo: str | None) -> tuple[str | None, str]:
    """Accept ``repo:path``, a path relative to ``repo``, or an absolute path inside an indexed repo."""
    if Path(spec).is_absolute():
        for name, root in conn.execute("SELECT name, root FROM repos"):
            try:
                return name, Path(spec).resolve().relative_to(Path(root).resolve()).as_posix()
            except (OSError, ValueError):
                continue
    repo_name, rest = _split_repo(conn, spec)
    return repo_name or repo, _normalize_path(rest)


def _name_matches(conn: sqlite3.Connection, seeds: Sequence[_Node]) -> list[Item]:
    """References in other repositories to names these seeds define (matched by name only)."""
    names: dict[str, _Node] = {}
    for seed in seeds:
        for name in _reference_names(seed):
            names.setdefault(name, seed)
    repo_ids = {seed.repo_id for seed in seeds}
    rows: list[tuple[int, str, str]] = []
    for batch in _batches(list(names)):
        rows += conn.execute(
            f"SELECT node_id, name, relation FROM unresolved WHERE name IN ({_marks(batch)}) "
            f"AND direction = 'out' AND repo_id NOT IN ({_marks(repo_ids)}) ORDER BY name, node_id",
            (*batch, *repo_ids),
        ).fetchall()
    nodes = _nodes_by_id(conn, [row[0] for row in rows])
    return [
        _item(nodes[node_id], relation=relation, direction="in", confidence="NAME_MATCH",
              note=f"names {name!r}, defined by {_clip(names[name].symbol)}")
        for node_id, name, relation in rows
    ]


def _reference_names(node: _Node) -> list[str]:
    """Names another repository would use to refer to this node."""
    if node.file_type != "code" or node.node_kind:
        return []
    if node.is_file:
        module = PurePosixPath(node.path).with_suffix("")
        names = [module.name, ".".join(module.parts)]
    else:
        name = node.symbol.removesuffix("()")
        # Methods (".run()") and qualified symbols ("Store.__init__()") are not names other code imports.
        names = [] if "." in name or " " in name else [name]
    return [name for name in dict.fromkeys(names) if len(name) >= 3]


# ----------------------------------------------------------------- findings


# Whole-folder copies (the copy scan, Chunk 11) explain many file-level overlaps, so they come first.
_METHOD_ORDER = {"folder_copy": -1, "exact_file": 0, "exact_section": 1, "token_clone": 2, "near_duplicate": 3, "semantic": 4}
_OTHERS_SHOWN = 3  # other locations named in one overlap line


_StoredLocation = tuple[str, str, int | None, int | None]  # repo, path, start line, end line


@dataclass(frozen=True)
class _StoredFinding:
    fingerprint: str
    method: str
    score: float
    action: str
    detail: str
    locations: tuple[_StoredLocation, ...]

    @property
    def handles(self) -> tuple[str, ...]:
        return tuple(location_handle(*loc) for loc in self.locations)

    @property
    def repos(self) -> frozenset[str]:
        return frozenset(loc[0] for loc in self.locations)

    def as_dict(self, known: bool) -> dict:
        locations = [{"repo": repo, "path": path, "start_line": start, "end_line": end,
                      "handle": location_handle(repo, path, start, end)} for repo, path, start, end in self.locations]
        return {"fingerprint": self.fingerprint, "method": self.method, "score": self.score, "action": self.action,
                "detail": self.detail, "known": known, "locations": locations}


def _stored_findings(conn: sqlite3.Connection, kind: FindingKind, repo: str | None) -> list[_StoredFinding]:
    locations: dict[int, list[_StoredLocation]] = defaultdict(list)
    for finding_id, *location in conn.execute(
        "SELECT l.finding_id, l.repo, l.path, l.start_line, l.end_line FROM finding_locations l "
        "JOIN findings f ON f.finding_id = l.finding_id WHERE f.kind = ? ORDER BY l.finding_id, l.position", (kind,)
    ):
        locations[finding_id].append(tuple(location))
    stored = [
        _StoredFinding(fingerprint, method, score, action, detail, tuple(locations[finding_id]))
        for finding_id, fingerprint, method, score, action, detail in conn.execute(
            "SELECT finding_id, fingerprint, method, score, action, detail FROM findings WHERE kind = ?", (kind,)
        )
    ]
    return [finding for finding in stored if repo is None or repo in finding.repos]


def overlaps_touching(conn: sqlite3.Connection | None, repo: str, path: str | None = None) -> list[dict]:
    """Stored overlaps with a place in ``repo`` (and at ``path``, if given), strongest first.

    Each is ``as_dict`` without ``known``. An unreadable or missing index gives an empty list.
    """
    if conn is None:
        return []
    try:
        stored = _stored_findings(conn, "overlap", repo)
    except sqlite3.Error:
        return []
    if path is not None:
        stored = [f for f in stored if any(loc[0] == repo and loc[1] == path for loc in f.locations)]
    return [{k: v for k, v in f.as_dict(False).items() if k != "known"} for f in _ranked_overlaps(stored)]


def _ranked_overlaps(stored: Sequence[_StoredFinding]) -> list[_StoredFinding]:
    """Strongest method first, then the most repositories, then the highest score."""
    return sorted(stored, key=lambda f: (_METHOD_ORDER.get(f.method, 9), -len(f.repos), -f.score, f.handles))


def _overlap_items(stored: Sequence[_StoredFinding]) -> list[Item]:
    """One item per overlap: its first location, the others and the suggested action in the note."""
    items: list[Item] = []
    for finding in _ranked_overlaps(stored):
        others = list(finding.handles[1:1 + _OTHERS_SHOWN])
        if len(finding.handles) > 1 + _OTHERS_SHOWN:
            others.append(f"{len(finding.handles) - 1 - _OTHERS_SHOWN} more")
        items.append(Item(handle=finding.handles[0], kind=finding.method,
                          note=f"{finding.detail}; with {', '.join(others)}; {finding.action}"))
    return items


def _gap_items(conn: sqlite3.Connection, stored: Sequence[_StoredFinding], repo: str | None) -> list[Item]:
    """One item per repository with failed checks, plus its pass and skip counts."""
    failed: dict[str, list[str]] = defaultdict(list)
    for finding in stored:
        failed[finding.handles[0]].append(finding.method.removeprefix("check:"))
    counts: dict[str, Counter[str]] = defaultdict(Counter)
    for name, status in conn.execute("SELECT repo, status FROM finding_checks"):
        counts[name][status] += 1
    actions = {f.method.removeprefix("check:"): f.action for f in stored}
    items = []
    for name in sorted(failed):
        tally = counts[name]
        extra = ", ".join(f"{tally[s]} {s}" for s in ("pass", "skip", "unknown") if tally[s])
        items.append(Item(handle=name, kind="checks", note=f"fails {', '.join(sorted(failed[name]))}; {extra}"))
    items += [Item(handle=f"fix {check}", note=action) for check, action in sorted(actions.items())]
    return items


def _findings_notes(scan: dict[str, str], baseline: Baseline | None, hidden: int) -> list[str]:
    notes = [f"scanned {scan.get('scanned_at', 'at an unknown time')[:16]}Z: {scan.get('files_read', '?')} files "
             f"compared, {scan.get('files_skipped', '?')} skipped (binary, generated, large or secret-like)"]
    if scan.get("semantic", "off") != "off":
        notes.append(f"semantic tier: {scan['semantic']}")
    if scan.get("unlisted"):
        notes.append(f"git could not list {scan['unlisted']}; those repositories were not compared")
    if baseline is None:
        notes.append("no baseline recorded, so every finding shows; index baseline marks the current ones as known")
    elif hidden:
        notes.append(f"{hidden} known finding{'s' if hidden != 1 else ''} hidden (baseline "
                     f"{baseline.recorded_at[:10]}); include_known shows them")
    return notes


# ---------------------------------------------------------------- freshness


@dataclass(frozen=True)
class _RepoState:
    name: str
    commit: str | None
    version: str | None
    built_at: datetime | None
    problems: tuple[str, ...]

    def line(self) -> str:
        built = _short_time(self.built_at)
        state = "; ".join(self.problems) or "current"
        return f"{self.name}: graph {(self.commit or 'unknown')[:8]} (Graphify {self.version or 'unknown'}), " \
               f"indexed {built}; {state}"


def _freshness(conn: sqlite3.Connection, repo_ids: Iterable[int]) -> tuple[str, ...]:
    states = _repo_states(conn, repo_ids)
    if len(states) <= _FRESHNESS_DETAIL:
        return tuple(state.line() for state in states)
    stale = [state for state in states if state.problems]
    times = [state.built_at for state in states if state.built_at]
    span = f"{_short_time(min(times))} to {_short_time(max(times))}" if times else "at unknown times"
    lines = [f"{len(states)} repositories indexed {span}; {len(states) - len(stale)} current"]
    lines += [state.line() for state in stale[:_FRESHNESS_DETAIL]]
    if len(stale) > _FRESHNESS_DETAIL:
        lines.append(f"{len(stale) - _FRESHNESS_DETAIL} more not current; run findings gap for all")
    return tuple(lines)


def _repo_states(conn: sqlite3.Connection, repo_ids: Iterable[int]) -> list[_RepoState]:
    wanted = set(repo_ids)
    rows = conn.execute(
        "SELECT r.repo_id, r.name, r.root, r.graph_path, m.commit_sha, m.graphify_version, m.built_at, "
        "m.graph_mtime_ns "
        "FROM repos r JOIN repo_meta m ON m.repo_id = r.repo_id ORDER BY r.name"
    ).fetchall()
    return [_repo_state(*row[1:]) for row in rows if row[0] in wanted]


def _repo_state(
    name: str, root: str, graph_path: str, commit: str | None, version: str | None, built_at: str,
    graph_mtime_ns: int,
) -> _RepoState:
    built = _parse_time(built_at)
    graph = Path(graph_path)
    problems: list[str] = []
    if not Path(root).is_dir():
        problems.append("repository folder missing")
    elif not graph.is_file():
        problems.append("graph file missing")
    elif graph.stat().st_mtime_ns != graph_mtime_ns:  # exact: clocks and file times differ in precision
        problems.append("graph changed after indexing; rebuild the index")
    head = head_commit(Path(root))
    if commit and head and head != commit:
        problems.append(f"HEAD is {head[:8]}, graph is from {commit[:8]}; rebuild the graph")
    if not version:
        problems.append("Graphify version not recorded (older graph format)")
    return _RepoState(name, commit, version, built, tuple(problems))


def head_commit(root: Path) -> str | None:
    """The commit a repository's HEAD points to, read from ``.git`` without running git."""
    try:
        git_dir = _git_dir(root)
        if git_dir is None:
            return None
        head = (git_dir / "HEAD").read_text(encoding="utf-8").strip()
        if not head.startswith("ref:"):
            return head or None
        return _read_ref(git_dir, head[4:].strip())
    except OSError:
        return None


def _git_dir(root: Path) -> Path | None:
    dot_git = root / ".git"
    if dot_git.is_dir():
        return dot_git
    if dot_git.is_file():  # worktree or submodule: "gitdir: <path>"
        text = dot_git.read_text(encoding="utf-8").strip()
        if text.startswith("gitdir:"):
            target = Path(text[len("gitdir:") :].strip())
            return target if target.is_absolute() else root / target
    return None


def _read_ref(git_dir: Path, ref: str) -> str | None:
    common = git_dir
    commondir = git_dir / "commondir"
    if commondir.is_file():
        common = git_dir / commondir.read_text(encoding="utf-8").strip()
    for base in (git_dir, common):
        if (base / ref).is_file():
            return (base / ref).read_text(encoding="utf-8").strip() or None
    packed = common / "packed-refs"
    if packed.is_file():
        for line in packed.read_text(encoding="utf-8").splitlines():
            sha, _, name = line.partition(" ")
            if name.strip() == ref:
                return sha
    return None


def _parse_time(text: str | None) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(text) if text else None
    except ValueError:
        return None
    if parsed is not None and parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _short_time(moment: datetime | None) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%MZ") if moment else "at an unknown time"
