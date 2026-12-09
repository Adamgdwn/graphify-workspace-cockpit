"""What is new and what is gone since the owner last checked (plan slice M8).

A check keeps a snapshot of the owner's work lists: the clean-up list for the chosen folders (M6), the
project pairs that overlap (M5) and the copy groups that need a look (the copy scan). The answer compares
today's lists with the last check: items new since then, items gone from the lists (cleaned up, or no longer
found) and pairs whose overlap count changed, plus the choices the owner recorded since. Marking a check
keeps today's lists as the new baseline and a line of counts in the history.

Everything here is read from the cockpit's own answers and kept in its local state; nothing in the chosen
folders is read or written.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from . import project_pairs as pp
from . import waste as waste_check
from .lookup_query import open_index
from .suggestions import item_key
from .working_copy_report import copy_report

SNAPSHOT_VERSION = 1
MAX_HISTORY = 30  # past checks kept as counts
MAX_LISTED = 50  # new and gone items listed per list; the rest are counted

PAIRS = "pairs"
COPY_GROUPS = "copy_groups"
LIST_LINKS = {PAIRS: "#overlaps", COPY_GROUPS: "#findings"}
LIST_TITLES = {PAIRS: "Overlapping project pairs, and projects with files repeated inside", COPY_GROUPS: "Copy groups that need a look (every scanned folder)"}


@dataclass(frozen=True)
class Inputs:
    """Today's lists; a list that could not be read is None, with the reason in ``notes``."""

    waste: Mapping | None
    pairs: Mapping | None
    copies: Mapping | None
    notes: tuple[str, ...] = ()


def read_inputs(waste: Mapping | None, waste_note: str | None, index_file: Path, pair_store: pp.DecisionStore,
                reviews: Mapping[str, dict]) -> Inputs:
    """Today's lists: the given clean-up answer, the project pairs from the index and the copy report."""
    notes = [waste_note] if waste_note else []
    conn = open_index(index_file)
    if conn is None:
        pairs = None
        notes.append("The lookup index is not built yet, so project pairs are left out.")
    else:
        try:
            pairs = pp.list_pairs(conn, pair_store)
        finally:
            conn.close()
    copies = copy_report(index_file, dict(reviews))
    if copies.get("status") != "ok":
        notes.append(f"Copy groups are left out: {copies.get('reason') or 'no copy scan yet'}.")
    return Inputs(waste, pairs, copies, tuple(notes))


# ------------------------------------------------------------- snapshots


def snapshot(inputs: Inputs, at: str) -> dict:
    """Today's lists as entries by lasting key, with the scope they came from."""
    lists: dict[str, dict] = {}
    waste = inputs.waste
    if waste is not None:
        for group in waste.get("kinds") or []:
            lists[group["kind"]] = _waste_list(group)
    if inputs.pairs is not None:
        lists[PAIRS] = _pair_list(inputs.pairs)
    if inputs.copies is not None and inputs.copies.get("status") == "ok":
        lists[COPY_GROUPS] = _copy_list(inputs.copies)
    return {
        "version": SNAPSHOT_VERSION,
        "at": at,
        "waste_rules": waste_check.RULES_VERSION,
        "waste_checked_at": waste.get("checked_at") if waste else None,
        "scope": sorted(p["name"] for p in (waste or {}).get("projects") or []),
        "lists": lists,
        "notes": list(inputs.notes),
    }


def _waste_list(group: Mapping) -> dict:
    items = [*(group.get("items") or []), *(group.get("ignored_items") or [])]
    entries = {}
    for item in items:
        place = f"{item['path']}:{item['line']}" if item.get("line") else item["path"]
        what = "" if item.get("what", "") in item["path"] else f" ({item['what']})"
        entries[item.get("key") or item_key(item)] = {
            "title": f"{item['project']}: {place}{what}", "project": item["project"],
            "ignored": item.get("choice") == "ignore",
        }
    return {"title": group["title"], "link": "#waste", "count": group.get("count", 0) + group.get("ignored", 0),
            "complete": not group.get("more"), "entries": entries}


def _pair_list(answer: Mapping) -> dict:
    entries = {}
    for pair in answer.get("pairs") or []:
        entries[f"pair:{pair['a']}::{pair['b']}"] = {
            "title": f"{pair['a']} and {pair['b']}", "count": pair.get("overlaps", 0),
            "link": f"#overlaps/{pair['a']}/{pair['b']}"}
    for within in answer.get("within") or []:
        entries[f"within:{within['project']}"] = {
            "title": f"{within['project']} (files repeated inside it)", "count": within.get("overlaps", 0),
            "link": f"#overlaps/{within['project']}/{within['project']}"}
    return {"title": LIST_TITLES[PAIRS], "link": LIST_LINKS[PAIRS], "count": len(entries), "complete": True,
            "entries": entries}


def _copy_list(report: Mapping) -> dict:
    entries = {g["fingerprint"]: {"title": g.get("summary") or g.get("keeper") or g["fingerprint"],
                                  "status": g.get("status")}
               for g in report.get("groups") or [] if g.get("needs_attention")}
    return {"title": LIST_TITLES[COPY_GROUPS], "link": LIST_LINKS[COPY_GROUPS], "count": len(entries),
            "complete": True, "entries": entries}


def counts(snap: Mapping) -> dict[str, int]:
    return {name: int(found.get("count", 0)) for name, found in (snap.get("lists") or {}).items()}


# ------------------------------------------------------------- the answer


def compare(before: Mapping | None, now: Mapping, decided: Mapping[str, int] | None = None,
            history: Iterable[Mapping] = ()) -> dict:
    """Today's lists against the last check: new, gone and changed per list, with notes on what limits it."""
    notes = list(now.get("notes") or [])
    shared_scope = None
    if before is not None:
        notes += _scope_notes(before, now)
        shared_scope = set(before.get("scope") or []) & set(now.get("scope") or [])
    old_lists = (before or {}).get("lists") or {}
    lists = [_compare_list(name, old_lists.get(name) if before is not None else None, found, shared_scope)
             for name, found in (now.get("lists") or {}).items()]
    return {
        "first": before is None,
        "since": before.get("at") if before else None,
        "now": now.get("at"),
        "waste_checked_at": now.get("waste_checked_at"),
        "lists": lists,
        "totals": {"new": sum(x["new_count"] for x in lists), "gone": sum(x["gone_count"] for x in lists),
                   "changed": sum(len(x["changed"]) for x in lists)},
        "decided_since": dict(decided or {}),
        "notes": notes,
        "history": list(history),
    }


def _scope_notes(before: Mapping, now: Mapping) -> list[str]:
    notes = []
    old, new = set(before.get("scope") or []), set(now.get("scope") or [])
    if new - old:
        notes.append(f"Chosen since the last check: {', '.join(sorted(new - old))}. Its clean-up items are not "
                     "counted as new.")
    if old - new:
        notes.append(f"No longer chosen: {', '.join(sorted(old - new))}. Its clean-up items are not counted as gone.")
    if before.get("waste_rules") != now.get("waste_rules"):
        notes.append("The clean-up rules changed since the last check, so some items may be new or gone because "
                     "of the rules rather than the files.")
    return notes


def _compare_list(name: str, old: Mapping | None, new: Mapping, shared_scope: set[str] | None) -> dict:
    answer = {"id": name, "title": new["title"], "link": new.get("link"), "before": old.get("count") if old else None,
              "now": new.get("count", 0), "new": [], "gone": [], "changed": [], "new_count": 0, "gone_count": 0,
              "note": None}
    if old is None:
        return answer
    if not (old.get("complete", True) and new.get("complete", True)):
        answer["note"] = (f"More than {waste_check.MAX_ITEMS} items, so this list is compared by count only.")
        return answer
    old_entries, new_entries = _in_scope(old["entries"], shared_scope), _in_scope(new["entries"], shared_scope)
    fresh = sorted((_shown(k, new_entries[k], new) for k in new_entries.keys() - old_entries.keys()),
                   key=lambda e: e["title"].lower())
    gone = sorted((_shown(k, old_entries[k], new) for k in old_entries.keys() - new_entries.keys()),
                  key=lambda e: e["title"].lower())
    changed = sorted(({**_shown(k, new_entries[k], new), "before": old_entries[k]["count"],
                       "now": new_entries[k]["count"]}
                      for k in new_entries.keys() & old_entries.keys()
                      if "count" in new_entries[k] and old_entries[k].get("count") != new_entries[k]["count"]),
                     key=lambda e: e["title"].lower())
    answer.update(new=fresh[:MAX_LISTED], gone=gone[:MAX_LISTED], changed=changed[:MAX_LISTED],
                  new_count=len(fresh), gone_count=len(gone))
    return answer


def _in_scope(entries: Mapping[str, Mapping], shared_scope: set[str] | None) -> dict[str, Mapping]:
    """Entries of projects chosen at both checks; entries that belong to no project are always kept."""
    if shared_scope is None:
        return dict(entries)
    return {k: e for k, e in entries.items() if "project" not in e or e["project"] in shared_scope}


def _shown(key: str, entry: Mapping, found: Mapping) -> dict:
    return {"key": key, "title": entry["title"], "link": entry.get("link") or found.get("link"),
            "ignored": bool(entry.get("ignored"))}


def decided_since(since: str | None, choices: Mapping[str, Mapping], pair_data: Mapping,
                  reviews: Mapping[str, Mapping]) -> dict[str, int]:
    """Choices the owner recorded after ``since``: clean-up choices, overlap decisions and copy reviews."""
    pairs = list((pair_data.get("pairs") or {}).values())
    stamps = {
        "clean_up": [c.get("at") for c in choices.values()],
        "overlaps": [item.get("at") for record in pairs for item in (record.get("items") or {}).values()]
        + [record.get("set_at") for record in pairs],
        "copies": [r.get("updated_at") for r in reviews.values() if r.get("kind") == "working_copies"],
    }
    start = _when(since)
    return {name: sum(1 for stamp in found if start and (moment := _when(stamp)) and moment > start)
            for name, found in stamps.items()}


def _when(stamp: object) -> datetime | None:
    try:
        moment = datetime.fromisoformat(str(stamp))
    except ValueError:
        return None
    return moment if moment.tzinfo else None


# ------------------------------------------------------------- the store


class ProgressStore:
    """The last check's snapshot (the baseline) and the counts of past checks."""

    def __init__(self, path: Path, write_json_atomic: Callable[[Path, object], None]):
        self.path = path
        self.write = write_json_atomic

    def load(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"baseline": None, "history": []}
        if not isinstance(data, dict):
            return {"baseline": None, "history": []}
        baseline = data.get("baseline")
        if not isinstance(baseline, dict) or baseline.get("version") != SNAPSHOT_VERSION:
            baseline = None
        history = data.get("history") if isinstance(data.get("history"), list) else []
        return {"baseline": baseline, "history": history}

    def mark(self, snap: Mapping) -> dict:
        """Keep ``snap`` as the baseline and its counts in the history."""
        data = self.load()
        history = [*data["history"], {"at": snap["at"], "counts": counts(snap)}][-MAX_HISTORY:]
        self.write(self.path, {"version": SNAPSHOT_VERSION, "baseline": dict(snap), "history": history})
        return {"baseline": dict(snap), "history": history}


def progress(store: ProgressStore, inputs: Inputs, at: str, decided: Callable[[str | None], Mapping[str, int]],
             *, mark: bool = False) -> dict:
    """The comparison with the last check; with ``mark``, today's lists become the new baseline first."""
    current = snapshot(inputs, at)
    data = store.mark(current) if mark else store.load()
    before = data["baseline"]
    since = before.get("at") if before else None
    return compare(before, current, decided(since), data["history"])


# ------------------------------------------------------------- output


def lines(answer: Mapping) -> list[str]:
    """The answer as short lines for an agent."""
    if answer["first"]:
        out = ["progress: no check kept yet; mark one with: python -m backend.lookup progress --mark",
               "today: " + "; ".join(f"{x['now']} {x['title'].lower()}" for x in answer["lists"])]
        return out + [f"note: {n}" for n in answer["notes"]]
    totals = answer["totals"]
    decided = answer["decided_since"]
    out = [f"since the check of {str(answer['since'])[:16].replace('T', ' ')}: {totals['new']} new, "
           f"{totals['gone']} gone, {totals['changed']} changed; decided since: {decided.get('clean_up', 0)} "
           f"clean-up, {decided.get('overlaps', 0)} overlap, {decided.get('copies', 0)} copy group"]
    for found in answer["lists"]:
        before = "?" if found["before"] is None else found["before"]
        out += ["", f"{found['title']}: {before} -> {found['now']}"]
        out += [f"  new: {e['title']}" for e in found["new"]]
        out += [f"  gone: {e['title']}" for e in found["gone"]]
        out += [f"  changed: {e['title']} {e['before']} -> {e['now']}" for e in found["changed"]]
        if found["new_count"] > len(found["new"]) or found["gone_count"] > len(found["gone"]):
            out.append(f"  ({found['new_count']} new and {found['gone_count']} gone in all; --json lists the first "
                       f"{MAX_LISTED} of each)")
        if found["note"]:
            out.append(f"  note: {found['note']}")
    out += [f"note: {n}" for n in answer["notes"]]
    out += ["", "gone means no longer found: cleaned up, or no longer matching a rule. "
                "Mark this check as seen with --mark."]
    return out
