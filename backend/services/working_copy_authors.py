"""Who made the changes a copy holds (Chunk 11, slice 11c).

After the comparison (``working_copy_status``), each copy's work is attributed:

- Commits it has that another copy lacks: the author and any
  ``Co-authored-by`` trailers, from ``git log --no-walk`` in the full-root copy.
  Only names are kept, not e-mail addresses or messages.
- Uncommitted changes, and files a copy compared by listing has that another
  lacks: matched to file edits recorded in the agent session logs on this
  machine, by path and time. Claude Code logs (``~/.claude/projects``) record
  each Edit or Write call with its file path; Codex logs (``~/.codex/sessions``)
  record each applied patch with its paths. A change matches an edit of the
  same path made from 30 minutes before to 1 minute after the file's modified
  time; the latest such edit wins.

Each change is labelled ``commit record``, ``agent session log`` or
``no record``. A change with no record is never assumed to be the owner's:
edits made through shell commands, other tools or by hand all look alike.

From the logs only paths, times, the agent, the session id and the model are
read and stored; the text of a session (prompts, replies, file contents, tool
output) is parsed in memory to find those fields and never kept. The logs are
large, so what was found is cached in the copy inventory per log file and a
log is read again only when its size or modified time changes.
"""

from __future__ import annotations

import json
import os
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Literal

from . import working_copies as wc
from . import working_copy_status as st

Source = Literal["commit record", "agent session log", "no record"]
LogFormat = Literal["claude", "codex"]

MATCH_BEFORE_NS = 30 * 60 * 1_000_000_000  # an edit up to 30 minutes before the file's time (a permission wait)
MATCH_AFTER_NS = 60 * 1_000_000_000  # or up to a minute after (the log line is written once the edit is done)
MAX_COMMITS = 500  # commits attributed per copy; the rest are counted, not read
SHOWN = 3  # authors or agents named in one report line

_EDIT_TOOLS = frozenset({"Edit", "Write", "MultiEdit", "NotebookEdit"})
_CLAUDE_MARK = b'"tool_use"'
_CODEX_MARKS = (b'"patch_apply_end"', b'"turn_context"', b'"session_meta"')


def path_key(path: str | Path) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


# ------------------------------------------------------------ session logs


@dataclass(frozen=True)
class LogSource:
    agent: str  # how the agent is named in the report
    format: LogFormat
    path: Path  # the folder holding the session logs (.jsonl), searched recursively


def default_sources(home: Path | None = None) -> tuple[LogSource, ...]:
    home = home or Path.home()
    return (LogSource("Claude Code", "claude", home / ".claude" / "projects"),
            LogSource("Codex", "codex", home / ".codex" / "sessions"))


def load_sources(roots_file: Path, home: Path | None = None) -> tuple[LogSource, ...]:
    """The ``agent_logs`` list in the roots file; the Claude Code and Codex defaults when the key is absent.

    Each entry is ``{"agent": "Claude Code", "format": "claude" | "codex", "path": "<absolute folder>"}``.
    An empty list reads no session logs, so every uncommitted change is ``no record``.
    """
    data = json.loads(roots_file.read_text(encoding="utf-8"))
    entries = data.get("agent_logs") if isinstance(data, dict) else None
    if entries is None:
        return default_sources(home)
    if not isinstance(entries, list):
        raise ValueError("agent_logs must be a list")
    sources = []
    for index, entry in enumerate(entries):
        agent, kind, raw = (entry.get(key) for key in ("agent", "format", "path")) if isinstance(entry, dict) else (
            None, None, None)
        if not isinstance(agent, str) or not agent.strip() or kind not in _READERS:
            raise ValueError(f"agent_logs {index}: needs an agent name and a format, 'claude' or 'codex'")
        if not isinstance(raw, str) or not Path(raw).is_absolute():
            raise ValueError(f"agent_logs {index}: path must be absolute")
        sources.append(LogSource(agent.strip(), kind, Path(raw)))
    return tuple(sources)


@dataclass(frozen=True)
class Edit:
    """One file edit recorded in an agent session log: where, when and by which session. No text."""

    path: str  # path_key of the edited file
    at_ns: int
    agent: str
    session: str
    model: str | None


def _when(text: object) -> int | None:
    if not isinstance(text, str):
        return None
    try:
        return int(datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp() * 1_000_000_000)
    except ValueError:
        return None


def claude_edits(log: Path, agent: str) -> Iterator[Edit]:
    """Edit, Write, MultiEdit and NotebookEdit calls in a Claude Code session log."""
    with log.open("rb") as stream:
        for line in stream:
            if _CLAUDE_MARK not in line:
                continue
            record = _record(line)
            message = record.get("message") if isinstance(record.get("message"), dict) else {}
            at = _when(record.get("timestamp"))
            if at is None:
                continue
            model = message.get("model") if isinstance(message.get("model"), str) else None
            for target in _edited_files(message):
                yield Edit(path_key(target), at, agent, str(record.get("sessionId") or log.stem), model)


def _edited_files(message: dict) -> Iterator[str]:
    """Absolute paths named by the edit tool calls in one assistant message."""
    for block in message.get("content") if isinstance(message.get("content"), list) else ():
        if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("name") in _EDIT_TOOLS:
            tool_input = block.get("input") if isinstance(block.get("input"), dict) else {}
            target = tool_input.get("file_path") or tool_input.get("notebook_path")
            if isinstance(target, str) and os.path.isabs(target):
                yield target


def codex_edits(log: Path, agent: str) -> Iterator[Edit]:
    """Successfully applied patches in a Codex session log; relative paths are joined to the session's folder."""
    session, cwd, model = log.stem, None, None
    with log.open("rb") as stream:
        for line in stream:
            if not any(mark in line for mark in _CODEX_MARKS):
                continue
            record = _record(line)
            payload = record.get("payload") if isinstance(record.get("payload"), dict) else {}
            kind = payload.get("type") or record.get("type")
            if kind == "session_meta":
                session, cwd = str(payload.get("id") or session), payload.get("cwd") or cwd
            elif kind == "turn_context":
                cwd, model = payload.get("cwd") or cwd, payload.get("model") or model
            elif kind == "patch_apply_end" and payload.get("success") is True:
                yield from _patch_edits(payload, _when(record.get("timestamp")), cwd, agent, session, model)


def _patch_edits(payload: dict, at: int | None, cwd: object, agent: str, session: str,
                 model: object) -> Iterator[Edit]:
    changes = payload.get("changes")
    if at is None or not isinstance(changes, dict):
        return
    for target in changes:
        if not os.path.isabs(target) and isinstance(cwd, str):
            target = os.path.join(cwd, target)
        if os.path.isabs(target):
            yield Edit(path_key(target), at, agent, session, model if isinstance(model, str) else None)


def _record(line: bytes) -> dict:
    try:
        record = json.loads(line)
    except ValueError:
        return {}
    return record if isinstance(record, dict) else {}


_READERS = {"claude": claude_edits, "codex": codex_edits}


LOG_SCHEMA = """
CREATE TABLE IF NOT EXISTS agent_logs (
    log_path TEXT PRIMARY KEY,
    size INTEGER NOT NULL,
    mtime_ns INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS agent_edits (
    log_path TEXT NOT NULL,
    path TEXT NOT NULL,
    at_ns INTEGER NOT NULL,
    agent TEXT NOT NULL,
    session TEXT NOT NULL,
    model TEXT
);
CREATE INDEX IF NOT EXISTS agent_edits_path ON agent_edits(path);
"""


@dataclass
class LogCounts:
    logs: int = 0
    read: int = 0  # read this time: new or changed since the last scan
    edits: int = 0
    unreadable: int = 0


def refresh_edits(conn: sqlite3.Connection, sources: Sequence[LogSource]) -> LogCounts:
    """Bring the cached edits up to date: read new or changed logs, forget logs that are gone."""
    conn.executescript(LOG_SCHEMA)
    known = {row[0]: (row[1], row[2]) for row in conn.execute("SELECT log_path, size, mtime_ns FROM agent_logs")}
    counts, seen = LogCounts(), set()
    for source in sources:
        for log in sorted(source.path.glob("**/*.jsonl")) if source.path.is_dir() else []:
            counts.logs += 1
            key = str(log)
            seen.add(key)
            stat = log.stat()
            if known.get(key) == (stat.st_size, stat.st_mtime_ns):
                continue
            try:
                found = list(_READERS[source.format](log, source.agent))
            except OSError:
                counts.unreadable += 1
                continue
            counts.read += 1
            _store_log(conn, key, stat, found)
    gone = [(key,) for key in known if key not in seen]
    conn.executemany("DELETE FROM agent_edits WHERE log_path = ?", gone)
    conn.executemany("DELETE FROM agent_logs WHERE log_path = ?", gone)
    counts.edits = conn.execute("SELECT count(*) FROM agent_edits").fetchone()[0]
    return counts


def _store_log(conn: sqlite3.Connection, key: str, stat: os.stat_result, found: Sequence[Edit]) -> None:
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute("DELETE FROM agent_edits WHERE log_path = ?", (key,))
        conn.execute("DELETE FROM agent_logs WHERE log_path = ?", (key,))
        conn.execute("INSERT INTO agent_logs(log_path, size, mtime_ns) VALUES (?, ?, ?)",
                     (key, stat.st_size, stat.st_mtime_ns))
        conn.executemany("INSERT INTO agent_edits(log_path, path, at_ns, agent, session, model) "
                         "VALUES (?, ?, ?, ?, ?, ?)",
                         [(key, e.path, e.at_ns, e.agent, e.session, e.model) for e in found])
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


class EditIndex:
    """Agent edits by path, for matching a changed file to the session that last wrote it."""

    def __init__(self, edits: Iterable[Edit]) -> None:
        self.by_path: dict[str, list[Edit]] = defaultdict(list)
        for edit in edits:
            self.by_path[edit.path].append(edit)

    @classmethod
    def load(cls, conn: sqlite3.Connection, paths: Iterable[str]) -> EditIndex:
        wanted = sorted(set(paths))
        edits: list[Edit] = []
        for start in range(0, len(wanted), 500):
            batch = wanted[start:start + 500]
            edits += [Edit(*row) for row in conn.execute(
                f"SELECT path, at_ns, agent, session, model FROM agent_edits WHERE path IN "
                f"({', '.join('?' * len(batch))})", batch)]
        return cls(edits)

    def match(self, path: str, mtime_ns: int) -> Edit | None:
        """The latest edit of this path from 30 minutes before to a minute after the file's modified time."""
        near = [e for e in self.by_path.get(path, ())
                if mtime_ns - MATCH_BEFORE_NS <= e.at_ns <= mtime_ns + MATCH_AFTER_NS]
        return max(near, key=lambda e: e.at_ns, default=None)


# ----------------------------------------------------------------- commits


@dataclass(frozen=True)
class CommitRecord:
    sha: str
    author: str
    at_ns: int
    coauthors: tuple[str, ...]  # names from Co-authored-by trailers, without e-mail addresses


_LOG_FORMAT = "%H%x1f%an%x1f%ct%x1f%(trailers:key=Co-authored-by,valueonly,separator=%x1e)%x1d"


def commit_records(folder: wc.Folder, shas: Iterable[str], git: wc.GitRunner) -> list[CommitRecord]:
    """Author, time and co-authors of the newest ``MAX_COMMITS`` of these commits, read in the copy that has them."""
    wanted = sorted(shas)
    if not wanted:
        return []
    # No --max-count: with --no-walk it makes git walk the history again. The newest are kept here instead.
    out = git(folder.path, ["log", "--no-walk", "--stdin", f"--format={_LOG_FORMAT}"], stdin="\n".join(wanted) + "\n")
    records = [_commit(part) for part in (out or "").split("\x1d")]
    return sorted((r for r in records if r is not None), key=lambda r: -r.at_ns)[:MAX_COMMITS]


def _commit(part: str) -> CommitRecord | None:
    fields = part.strip("\r\n").split("\x1f")
    if len(fields) != 4 or not fields[2].strip().isdigit():
        return None
    sha, author, at, trailers = fields
    names = (_name(value) for value in trailers.split("\x1e"))
    coauthors = tuple(dict.fromkeys(name for name in names if name and name != author.strip()))
    return CommitRecord(sha.strip(), author.strip(), int(at) * 1_000_000_000, coauthors)


def _name(trailer: str) -> str:
    return trailer.split("<", 1)[0].strip()


# ------------------------------------------------------------- attribution


@dataclass(frozen=True)
class Change:
    path: str  # relative to the copy
    source: Source
    edit: Edit | None = None  # the matching agent edit, for "agent session log"


@dataclass
class CopyAuthors:
    commits: list[CommitRecord] = field(default_factory=list)
    commits_unread: int = 0  # commits beyond MAX_COMMITS, counted only
    changes: list[Change] = field(default_factory=list)


def own_commits(status: st.GroupStatus, copy: int) -> set[str]:
    """Commits this copy has that at least one other git copy in the verdict lacks."""
    state = status.states.get(copy)
    if state is None:
        return set()
    shas: set[str] = set()
    for other in status.pool:
        if other != copy and other in status.states and status.pair(copy, other).basis == "commits":
            shas |= state.commits - status.states[other].known
    return shas


def changed_paths(status: st.GroupStatus, copy: int) -> list[str]:
    """Uncommitted paths of a git copy, or the files a copy compared by listing has that another lacks.

    A git copy's other differences are its commits, which carry their own record.
    """
    state = status.states.get(copy)
    if state is not None:
        return list(state.changes)
    paths: set[str] = set()
    for other in status.pool:
        if other != copy:
            pair = status.pair(copy, other)
            if pair.basis == "files":
                paths |= set(pair.side(copy).only) | set(pair.side(copy).newer)
    return sorted(paths)


def attribute_group(folders: Sequence[wc.Folder], status: st.GroupStatus, edits: EditIndex,
                    git: wc.GitRunner = wc.run_git) -> dict[int, CopyAuthors]:
    """Who made the work each copy in the verdict holds. Copies with no such work are left out."""
    found: dict[int, CopyAuthors] = {}
    for copy in status.pool:
        folder, shas, paths = folders[copy], own_commits(status, copy), changed_paths(status, copy)
        if not shas and not paths:
            continue
        records = commit_records(folder, shas, git)
        authors = CopyAuthors(records, max(0, len(shas) - len(records)))
        for rel in paths:
            info = folder.files.get(rel)
            edit = edits.match(path_key(folder.path / rel), info.mtime_ns) if info else None
            authors.changes.append(Change(rel, "agent session log", edit) if edit else Change(rel, "no record"))
        found[copy] = authors
    return found


def wanted_paths(folders: Sequence[wc.Folder], statuses: Sequence[st.GroupStatus]) -> set[str]:
    """Every changed path the attribution will look up, so only those edits are loaded."""
    return {path_key(folders[copy].path / rel) for status in statuses for copy in status.pool
            for rel in changed_paths(status, copy)}


def attribute(result: wc.CopyScan, statuses: Sequence[st.GroupStatus], edits: EditIndex,
              git: wc.GitRunner = wc.run_git) -> list[dict[int, CopyAuthors]]:
    return [attribute_group(result.folders, status, edits, git) for status in statuses]


# ------------------------------------------------------------------ report


def who_lines(folders: Sequence[wc.Folder], authors: dict[int, CopyAuthors]) -> list[str]:
    return [f"    who, {folders[copy].handle}: {who_text(as_dict(found))}" for copy, found in authors.items()]


def who_text(found: dict) -> str:
    """One line from a copy's stored attribution (``as_dict``): commits by author, changed files by record."""
    parts = []
    commits = len(found["commits"]) + found["commits_unread"]
    if commits:
        tally = Counter(_commit_label(record) for record in found["commits"])
        parts.append(f"{commits} commit{'s' if commits != 1 else ''} (commit record: {_tally(tally)}"
                     + (f"; {found['commits_unread']} not read" if found["commits_unread"] else "") + ")")
    changes = found["changes"]
    if changes:
        tally = Counter(_change_label(change) for change in changes)
        parts.append(f"{len(changes)} changed file{'s' if len(changes) != 1 else ''} ({_tally(tally)})")
    return "; ".join(parts)


def _commit_label(record: dict) -> str:
    return record["author"] + (f" with {', '.join(record['coauthors'])}" if record["coauthors"] else "")


def _change_label(change: dict) -> str:
    if change["source"] != "agent session log":
        return change["source"]
    model = f", {change['model']}" if change.get("model") else ""
    return f"agent session log: {change['agent']}{model}"


def _tally(tally: Counter) -> str:
    named = [f"{name} {count}" for name, count in tally.most_common(SHOWN)]
    rest = sum(tally.values()) - sum(count for _, count in tally.most_common(SHOWN))
    return ", ".join(named) + (f", others {rest}" if rest else "")


# ----------------------------------------------------------------- storage


AUTHORS_SCHEMA = """
CREATE TABLE IF NOT EXISTS copy_authors (
    fingerprint TEXT NOT NULL,
    handle TEXT NOT NULL,
    detail TEXT NOT NULL,
    PRIMARY KEY (fingerprint, handle)
);
"""


def write_authors(conn: sqlite3.Connection, result: wc.CopyScan, found: Sequence[dict[int, CopyAuthors]]) -> None:
    """Replace the stored attribution, one row per copy with work: commit authors, and each change's source."""
    conn.executescript(AUTHORS_SCHEMA)
    rows = [(finding.fingerprint, result.folders[copy].handle, json.dumps(as_dict(authors), sort_keys=True))
            for finding, group in zip(result.findings(), found, strict=True) for copy, authors in group.items()]
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute("DELETE FROM copy_authors")
        conn.executemany("INSERT INTO copy_authors(fingerprint, handle, detail) VALUES (?, ?, ?)", rows)
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def as_dict(found: CopyAuthors) -> dict:
    return {
        "commits": [{"sha": r.sha, "author": r.author, "coauthors": list(r.coauthors), "at_ns": r.at_ns,
                     "source": "commit record"} for r in found.commits],
        "commits_unread": found.commits_unread,
        "changes": [{"path": c.path, "source": c.source,
                     **({"agent": c.edit.agent, "model": c.edit.model, "session": c.edit.session,
                         "at_ns": c.edit.at_ns} if c.edit else {})} for c in found.changes],
    }
