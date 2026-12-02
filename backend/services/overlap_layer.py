"""Overlap findings drawn as lines on the Map's Overview.

Every overlap finding has locations (repository and path) and a score from 0 to 1: 1 for
exact copies, the share of the smaller file that is duplicated for clones and near
duplicates, and cosine similarity for similar meaning. The Overview draws one line for each
pair of groups that share findings, as heavy as the summed scores, and a ghost node for each
repository that is not on the map, so overlap with outside work still shows as a line.

Which group a location belongs to is the Map's rule, passed in as `group_of`.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from itertools import combinations

OUTSIDE_PREFIX = "outside:"
MAX_FINGERPRINTS = 200  # per line, enough to list the findings behind it

GroupOf = Callable[[str, str], "str | None"]


@dataclass
class _Tally:
    count: int = 0
    weight: float = 0.0
    methods: Counter = field(default_factory=Counter)
    fingerprints: list[str] = field(default_factory=list)

    def add(self, finding: Mapping) -> None:
        self.count += 1
        self.weight += float(finding.get("score") or 0.0)
        self.methods[str(finding.get("method") or "")] += 1
        if len(self.fingerprints) < MAX_FINGERPRINTS:
            self.fingerprints.append(str(finding["fingerprint"]))

    def as_dict(self) -> dict:
        return {
            "count": self.count,
            "weight": round(self.weight, 3),
            "methods": dict(self.methods.most_common()),
            "fingerprints": self.fingerprints,
        }


def _places(finding: Mapping, group_of: GroupOf) -> list[str]:
    """The distinct groups (or outside repositories) holding a finding's locations, in order."""
    places: list[str] = []
    for location in finding.get("locations") or ():
        place = group_of(str(location["repo"]), str(location["path"]))
        place = place if place is not None else OUTSIDE_PREFIX + str(location["repo"])
        if place not in places:
            places.append(place)
    return places


def _outside(place: str) -> bool:
    return place.startswith(OUTSIDE_PREFIX)


def _tally(finding: Mapping, places: list[str], lines: dict[tuple[str, str], _Tally], inside: dict[str, _Tally]) -> None:
    """Count a finding inside its one group, or on a line for each pair of its places with an end on the map."""
    if len(places) == 1:
        inside.setdefault(places[0], _Tally()).add(finding)
        return
    for pair in combinations(sorted(places), 2):
        if not (_outside(pair[0]) and _outside(pair[1])):
            lines.setdefault(pair, _Tally()).add(finding)


def overlap_layer(findings: Iterable[Mapping], group_of: GroupOf, *, include: Callable[[Mapping], bool]) -> dict:
    """Lines between groups that share overlap findings, overlap inside one group, and ghosts.

    Findings with no location on the map are left out: they would only connect ghosts.
    """
    lines: dict[tuple[str, str], _Tally] = {}
    inside: dict[str, _Tally] = {}
    shown = 0
    for finding in findings:
        places = _places(finding, group_of) if include(finding) else []
        if not places or all(_outside(place) for place in places):
            continue
        shown += 1
        _tally(finding, places, lines, inside)
    ghosts = sorted({place for pair in lines for place in pair if _outside(place)})
    return {
        "lines": [
            {"source": source, "target": target, **tally.as_dict()}
            for (source, target), tally in sorted(lines.items(), key=lambda item: -item[1].weight)
        ],
        "inside": {place: tally.as_dict() for place, tally in inside.items()},
        "ghosts": [{"id": ghost, "label": ghost[len(OUTSIDE_PREFIX):]} for ghost in ghosts],
        "shown_findings": shown,
    }
